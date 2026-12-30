"""Zeus function calling + histórico — Python puro, sem dependência nova.

O LLM recebe histórico (últimas mensagens) + lista de ferramentas com
descrição clara e escolhe: chamar ferramenta ou só responder.
Loop: pensa -> ferramenta -> resultado -> próximo passo, com limite.
Ação séria (apagar/gastar/mensagem/login) exige confirmação de Danilo.
Atalhos determinísticos v108 continuam ANTES daqui (rápidos, sem LLM);
este módulo só entra na conversa livre. Persona Engine prefixa o system.
"""
import json

MAX_PASSOS_PADRAO = 4
MAX_HISTORICO = 10

FERRAMENTAS = [
    {"type": "function", "function": {
        "name": "busca_web",
        "description": "Buscar na web pública quando a resposta depende de fato atual ou externo (notícia, preço, cotação, lançamento). Não usar para conversa, opinião ou fato já no histórico/memória.",
        "parameters": {"type": "object", "properties": {
            "consulta": {"type": "string", "description": "Consulta curta e específica"}},
            "required": ["consulta"]}}},
    {"type": "function", "function": {
        "name": "memoria_ler",
        "description": "Ler memória do Danilo (R2 primeiro, B2 reserva): fatos, preferências, decisões e aprendizado já guardados. Usar quando ele perguntar algo sobre ele, a família, o Zeus ou decisões passadas. Somente leitura.",
        "parameters": {"type": "object", "properties": {
            "tema": {"type": "string", "description": "Tema/fato procurado"}},
            "required": ["tema"]}}},
    {"type": "function", "function": {
        "name": "calculadora_relogio",
        "description": "Conta matemática, porcentagem, hora ou data atual, calculado localmente sem LLM. Usar para qualquer cálculo exato.",
        "parameters": {"type": "object", "properties": {
            "expressao": {"type": "string", "description": "Expressão ou pedido, ex. '15% de 200' ou 'que horas são'"}},
            "required": ["expressao"]}}},
    {"type": "function", "function": {
        "name": "clima",
        "description": "Temperatura/clima atual ou previsão de uma cidade (padrão Ipatinga). Não usar para temperatura de processador/equipamento.",
        "parameters": {"type": "object", "properties": {
            "cidade": {"type": "string", "description": "Cidade; vazio = Ipatinga"},
            "quando": {"type": "string", "enum": ["agora", "amanha"]}},
            "required": []}}},
    {"type": "function", "function": {
        "name": "navegador_computador",
        "description": "Pedir ao computador do Zeus (Codespaces/Oracle) para abrir navegador e executar tarefa em site: buscar, ler página, conferir algo. Login em site para e pede autorização de Danilo; nunca digita senha.",
        "parameters": {"type": "object", "properties": {
            "tarefa": {"type": "string", "description": "Tarefa completa e específica para o navegador"}},
            "required": ["tarefa"]}}},
    {"type": "function", "function": {
        "name": "github_ler",
        "description": "Ler GitHub do Danilo (repo zeus_pwa): arquivos, PRs, issues, status. Somente leitura; escrever/mergear é ação séria e pede confirmação fora daqui.",
        "parameters": {"type": "object", "properties": {
            "pedido": {"type": "string", "description": "O que ler, ex. 'PRs abertas' ou 'arquivo agentes/zeus_persona.py'"}},
            "required": ["pedido"]}}},
]

# Ferramentas/ações que nunca executam sem confirmação explícita de Danilo.
ACOES_SERIAS = ("apagar", "deletar", "gastar", "comprar", "pagar",
                "enviar_mensagem", "mergear", "login", "senha")


def _seria(nome, args):
    texto = (nome + " " + json.dumps(args or {}, ensure_ascii=False)).lower()
    return any(s in texto for s in ACOES_SERIAS)


def normalizar_historico(historico, limite=MAX_HISTORICO):
    """Últimas mensagens válidas user/assistant, truncadas. Resolve 'isso/aquilo'."""
    saida = []
    for h in (historico or [])[-limite:]:
        if isinstance(h, dict) and h.get("role") in ("user", "assistant") and h.get("content"):
            saida.append({"role": h["role"], "content": str(h["content"])[:2000]})
    return saida


def montar_mensagens(mensagem, historico=None, system_persona=""):
    system = (system_persona + "\n\n" if system_persona else "") + (
        "Você é o Zeus, agente do Danilo. Use o histórico para entender "
        "referências como 'isso' e 'aquilo'. Escolha uma ferramenta só "
        "quando ela for necessária; se der para responder direto, responda. "
        "Depois do resultado da ferramenta, confira se resolveu; se não, "
        "tente outro caminho ou diga o que faltou. Nunca invente resultado "
        "de ferramenta. Ação séria (apagar, gastar, enviar mensagem, "
        "login) só com confirmação de Danilo.")
    return ([{"role": "system", "content": system}]
            + normalizar_historico(historico)
            + [{"role": "user", "content": str(mensagem)[:4000]}])


def _extrair_chamadas(resposta):
    """Aceita tool_calls nativo ou JSON de texto (provedor sem function calling)."""
    if not isinstance(resposta, dict):
        return [], str(resposta or "")
    chamadas = resposta.get("tool_calls") or []
    norm = []
    for c in chamadas:
        f = c.get("function", c) if isinstance(c, dict) else {}
        args = f.get("arguments", f.get("args", {}))
        if isinstance(args, str):
            try:
                args = json.loads(args)
            except ValueError:
                args = {}
        if f.get("name"):
            norm.append({"name": f["name"], "args": args or {}})
    conteudo = resposta.get("content") or ""
    if not norm and conteudo.strip().startswith("{"):
        try:
            d = json.loads(conteudo)
            if d.get("ferramenta"):
                norm.append({"name": d["ferramenta"], "args": d.get("args", {})})
                conteudo = ""
        except ValueError:
            pass
    return norm, conteudo


def executar_loop(mensagem, historico, llm_fn, executores,
                  system_persona="", max_passos=MAX_PASSOS_PADRAO,
                  confirmado=False):
    """llm_fn(mensagens, ferramentas) -> dict; executores: nome -> fn(args)->str/dict.
    Retorna {resposta, passos:[{ferramenta,args,resultado}], acao}."""
    mensagens = montar_mensagens(mensagem, historico, system_persona)
    passos = []
    for _ in range(max(1, max_passos)):
        chamadas, conteudo = _extrair_chamadas(llm_fn(mensagens, FERRAMENTAS))
        if not chamadas:
            return {"resposta": conteudo, "passos": passos, "acao": "conversa_toolcall"}
        for chamada in chamadas:
            nome, args = chamada["name"], chamada["args"]
            if _seria(nome, args) and not confirmado:
                return {"resposta": ("Isso é ação séria e precisa da sua "
                                      "confirmação antes, Danilo: " + nome),
                        "passos": passos, "acao": "aguardando_confirmacao"}
            fn = executores.get(nome)
            if fn is None:
                resultado = "ferramenta desconhecida: " + nome
            else:
                try:
                    resultado = fn(args)
                except Exception as e:  # ferramenta falhou: LLM decide outro caminho
                    resultado = "erro na ferramenta %s: %s" % (nome, e)
            passos.append({"ferramenta": nome, "args": args, "resultado": resultado})
            mensagens.append({"role": "assistant", "content": "",
                              "tool_calls": [{"function": {"name": nome,
                                              "arguments": json.dumps(args)}}]})
            mensagens.append({"role": "tool", "name": nome,
                              "content": str(resultado)[:4000]})
    return {"resposta": "Cheguei no limite de passos sem fechar, Danilo. "
                         "Último resultado: " + str(passos[-1]["resultado"])[:500]
                         if passos else "Não consegui avançar, Danilo.",
            "passos": passos, "acao": "limite_passos"}

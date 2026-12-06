"""Módulo de acessibilidade do Zeus 3.0.

Deixa as respostas do Zeus mais claras e fáceis de ler, em pt-BR, para
qualquer pessoa — inclusive quem lê com dificuldade, usa leitor de tela
ou acompanha o Zeus pelo Telegram.

O que este módulo faz:
- resume respostas longas em "resumo + detalhes";
- reescreve textos com jargão técnico em linguagem simples;
- monta resumos estruturados (resumo, pontos, próxima ação);
- formata mensagens claras para o Telegram, sem Markdown que atrapalhe
  a leitura e respeitando o limite de caracteres;
- oferece o texto de ajuda com os comandos do dia a dia;
- verifica se um texto está fácil de ler e diz o que melhorar.

Contratos compartilhados com os demais módulos do agente (`agentes/`):
- Só stdlib. NUNCA importa streamlit, app.py nem bot_telegram.py.
- Sem rede, sem arquivos, sem segredos: nenhuma função lê
  `.streamlit/secrets.toml`, guarda chave ou imprime segredo em log.
- Funções puras: recebem texto e devolvem texto ou dict. Nenhuma função
  levanta exceção por entrada vazia ou malformada — entrada vazia
  devolve um resultado vazio sensato.
- O orquestrador (`orquestrador_evolucao.py`) usa este módulo para
  formatar a mensagem de confirmação enviada ao Telegram
  (`formatar_mensagem_confirmacao`), via `formatar_mensagem_telegram`
  e `formatar_resposta_clara`.
"""

from __future__ import annotations

import re

__all__ = [
    "formatar_resposta_clara",
    "versao_simples",
    "resumir_texto",
    "formatar_mensagem_telegram",
    "texto_ajuda",
    "checar_legibilidade",
]

# Limite de palavras para uma frase ser considerada fácil de ler.
_MAX_PALAVRAS_FRASE = 25

# Verbos que indicam um próximo passo claro para quem lê.
_VERBOS_ACAO = (
    "faça", "fazer", "responda", "responder", "confirme", "confirmar",
    "revise", "revisar", "teste", "testar", "envie", "enviar",
    "aplique", "aplicar", "verifique", "verificar", "corrija",
    "corrigir", "atualize", "atualizar", "aprove", "aprovar",
    "siga", "seguir", "abra", "abrir", "crie", "criar", "escolha",
    "escolher", "clique", "clicar", "acesse", "acessar", "leia", "ler",
    "anote", "anotar", "aguarde", "aguardar", "reinicie", "reiniciar",
    "instale", "instalar", "configure", "configurar", "salve", "salvar",
)

# Jargão técnico -> palavra comum. Só substitui palavras inteiras e
# nunca inventa conteúdo: o sentido da frase é mantido.
_JARGAO = {
    "executar": "fazer",
    "execução": "fazer",
    "configuração": "ajuste",
    "configurar": "ajustar",
    "repositório": "pasta do projeto",
    "implementar": "criar",
    "implementação": "criação",
    "deploy": "publicação",
    "commit": "salvamento",
    "branch": "cópia de trabalho",
    "merge": "junção",
    "pull request": "pedido de mudança",
    "autenticação": "login",
    "interface": "tela",
    "backend": "parte interna",
    "frontend": "parte visível",
    "cache": "memória temporária",
    "bug": "falha",
    "refatorar": "organizar o código",
    "integração": "ligação",
    "pipeline": "etapas automáticas",
    "endpoint": "endereço do serviço",
    "token": "chave de acesso",
    "webhook": "aviso automático",
    "workflow": "fluxo de trabalho",
    "framework": "ferramenta base",
    "debug": "correção de falha",
    "deployar": "publicar",
    "log": "registro",
    "rollback": "voltar atrás",
    "hash": "código",
}


def _dividir_frases(texto: str) -> list[str]:
    """Divide um texto em frases, sem quebrar em abreviações comuns."""
    texto = " ".join((texto or "").split())
    if not texto:
        return []
    # Quebra em . ! ? seguidos de espaço e maiúscula (ou fim do texto),
    # sem quebrar abreviações como "Sr.", "Ex." ou "v.".
    partes = re.split(r"(?<=[.!?])\s+(?=[A-ZÀ-Ú0-9\"“(])", texto)
    frases = [p.strip() for p in partes if p.strip()]
    return frases


def _palavras(texto: str) -> list[str]:
    """Lista as palavras de um texto, sem pontuação."""
    return re.findall(r"[A-Za-zÀ-ú0-9]+", texto or "")


def _tem_verbo_acao(texto: str) -> bool:
    """True se o texto contém um verbo de ação (um próximo passo claro)."""
    palavras = {p.lower() for p in _palavras(texto)}
    return bool(palavras & set(_VERBOS_ACAO))


def _substituir_jargao(frase: str) -> str:
    """Troca jargão técnico por palavras comuns, mantendo a frase."""
    resultado = frase
    # Expressões com mais de uma palavra primeiro ("pull request").
    for termo, simples in sorted(_JARGAO.items(), key=lambda item: -len(item[0])):
        padrao = re.compile(r"\b" + re.escape(termo) + r"\b", re.IGNORECASE)

        def _trocar(match: "re.Match[str]", simples: str = simples) -> str:
            original = match.group(0)
            if original[:1].isupper():
                return simples[:1].upper() + simples[1:]
            return simples

        resultado = padrao.sub(_trocar, resultado)
    return resultado


def _quebrar_frase_longa(frase: str) -> list[str]:
    """Quebra uma frase longa em frases curtas, uma ideia por frase."""
    if len(_palavras(frase)) <= 18:
        return [frase]
    # Tenta quebrar nas vírgulas.
    pedacos = [p.strip() for p in frase.split(",") if p.strip()]
    if len(pedacos) > 1 and all(len(_palavras(p)) <= 18 for p in pedacos):
        return [_terminar(p) for p in pedacos]
    # Tenta quebrar nas conjunções mais comuns.
    for conj in (" mas ", " e ", " que ", " porque ", " quando ", " para "):
        if conj in frase.lower():
            partes = re.split(conj, frase, maxsplit=1, flags=re.IGNORECASE)
            if len(partes) == 2 and all(len(_palavras(p)) <= 18 for p in partes):
                primeira = _terminar(partes[0].strip())
                segunda = _terminar((conj.strip().capitalize() + " " + partes[1].strip()))
                return [primeira, segunda]
    # Não achou um ponto bom de quebra: devolve a frase como está.
    return [frase]


def _terminar(frase: str) -> str:
    """Garante que a frase termina com ponto final."""
    frase = frase.strip()
    if not frase:
        return frase
    if frase[-1] in ".!?":
        return frase
    return frase + "."


def formatar_resposta_clara(texto: str, titulo: str = "") -> str:
    """Formata uma resposta para leitura fácil.

    Começa com um resumo de 1 a 2 linhas ("Resumo: ...") e depois traz
    os detalhes em frases curtas, uma por linha. Se o texto já tiver
    estrutura (linhas ou listas), ela é preservada; se for um bloco
    corrido, ele é quebrado em resumo + detalhes.

    Args:
        texto: a resposta original do Zeus.
        titulo: título opcional, colocado no topo da resposta.

    Returns:
        A resposta formatada, em texto puro.
    """
    texto = (texto or "").strip()
    if not texto:
        saida = ["Resumo: sem conteúdo para mostrar."]
        if titulo:
            saida.insert(0, titulo.strip())
        return "\n".join(saida)

    linhas = [ln.strip() for ln in texto.splitlines() if ln.strip()]
    estruturado = len(linhas) > 1 or any(
        ln.startswith(("•", "-", "*", "1.", "2.", "3.")) for ln in linhas
    )

    frases = _dividir_frases(texto)
    if not frases:
        frases = [texto]
    resumo = " ".join(frases[:2])
    resto = frases[2:]

    saida: list[str] = []
    if titulo:
        saida.append(titulo.strip())
        saida.append("")
    saida.append("Resumo: " + _terminar(resumo))

    if estruturado:
        # Preserva a estrutura original depois do resumo.
        saida.append("")
        saida.append("Detalhes:")
        corpo = texto
        # Evita repetir no corpo as frases que já estão no resumo.
        for frase in frases[:2]:
            corpo = corpo.replace(frase, "", 1)
        corpo = "\n".join(ln for ln in corpo.splitlines() if ln.strip())
        if corpo:
            saida.append(corpo)
        elif resto:
            saida.extend("• " + _terminar(f) for f in resto)
    elif resto:
        saida.append("")
        saida.append("Detalhes:")
        saida.extend("• " + _terminar(f) for f in resto)
    return "\n".join(saida)


def versao_simples(texto: str) -> str:
    """Reescreve um texto em linguagem simples, sem LLM.

    Quebra frases longas em frases curtas (uma ideia por frase) e
    substitui jargão técnico por palavras comuns, usando um pequeno
    dicionário interno. Não inventa conteúdo nem muda o sentido.

    Args:
        texto: o texto original.

    Returns:
        O mesmo conteúdo, em linguagem mais simples.
    """
    texto = (texto or "").strip()
    if not texto:
        return ""
    frases_simples: list[str] = []
    for frase in _dividir_frases(texto):
        simples = _substituir_jargao(frase)
        frases_simples.extend(_quebrar_frase_longa(simples))
    return " ".join(_terminar(f) for f in frases_simples)


def resumir_texto(texto: str, max_frases: int = 3) -> dict:
    """Faz um resumo estruturado e extrativo de um texto.

    Escolhe as frases mais relevantes: as primeiras frases e as que
    trazem números ou nomes próprios. Não gera frases novas — só
    reaproveita frases do texto original.

    Args:
        texto: o texto a resumir.
        max_frases: quantas frases vão para o resumo e para os pontos.

    Returns:
        {"resumo": str, "pontos": [str, ...], "acao": str} — "acao" é a
        primeira frase com verbo de ação (o próximo passo), ou "".
    """
    texto = (texto or "").strip()
    if not texto:
        return {"resumo": "", "pontos": [], "acao": ""}

    frases = _dividir_frases(texto)
    if not frases:
        return {"resumo": texto, "pontos": [texto], "acao": ""}

    max_frases = max(1, int(max_frases))

    def _relevancia(indice: int, frase: str) -> float:
        pontos = 0.0
        if indice == 0:
            pontos += 3.0
        elif indice == 1:
            pontos += 1.5
        if re.search(r"\d", frase):
            pontos += 2.0
        # Nomes próprios: palavra com maiúscula no meio da frase.
        if re.search(r"\s[A-ZÀ-Ú][a-zà-ú]", frase):
            pontos += 1.5
        if _tem_verbo_acao(frase):
            pontos += 1.0
        if len(_palavras(frase)) > _MAX_PALAVRAS_FRASE:
            pontos -= 1.0
        return pontos

    ordem = sorted(
        range(len(frases)),
        key=lambda i: (-_relevancia(i, frases[i]), i),
    )
    escolhidas = sorted(ordem[:max_frases])
    resumo_frases = [_terminar(frases[i]) for i in escolhidas]

    acao = ""
    # Prefere a frase que COMEÇA com um verbo de ação ("Responda...",
    # "Confirme..."): é o próximo passo mais direto. Se não houver,
    # usa a primeira frase que contenha um verbo de ação.
    for frase in frases:
        primeira = _palavras(frase)
        if primeira and primeira[0].lower() in _VERBOS_ACAO:
            acao = _terminar(frase)
            break
    if not acao:
        for frase in frases:
            if _tem_verbo_acao(frase):
                acao = _terminar(frase)
                break

    return {
        "resumo": " ".join(resumo_frases),
        "pontos": resumo_frases,
        "acao": acao,
    }


def formatar_mensagem_telegram(
    titulo: str,
    resumo: str,
    detalhes: str = "",
    acao: str = "",
    limite: int = 4000,
) -> str:
    """Monta uma mensagem de Telegram clara e estruturada.

    Título em destaque, resumo, detalhes e ação, em texto puro — sem
    asteriscos, colchetes soltos ou outro Markdown que quebre a leitura
    (leitores de tela leem o texto como ele é). Se a mensagem passar do
    limite, os detalhes são cortados com o aviso "[continua...]"; o
    título e a ação nunca são cortados.

    Args:
        titulo: título da mensagem (nunca é cortado).
        resumo: resumo curto (cortado só se for o último recurso).
        detalhes: detalhes opcionais (primeiros a serem cortados).
        acao: próximo passo / ação (nunca é cortado).
        limite: tamanho máximo da mensagem, em caracteres.

    Returns:
        A mensagem pronta para enviar ao Telegram.
    """
    titulo = (titulo or "Zeus").strip()
    resumo = (resumo or "").strip()
    detalhes = (detalhes or "").strip()
    acao = (acao or "").strip()
    limite = max(1, int(limite))
    aviso = "[continua...]"

    def _montar(resumo_txt: str, detalhes_txt: str) -> str:
        partes = [titulo.upper(), "", "Resumo:", resumo_txt]
        if detalhes_txt:
            partes += ["", "Detalhes:", detalhes_txt]
        if acao:
            partes += ["", "Ação:", acao]
        return "\n".join(partes)

    mensagem = _montar(resumo, detalhes)
    if len(mensagem) <= limite:
        return mensagem

    # 1) Corta os detalhes, com aviso, até caber. O trecho "\n\nDetalhes:\n"
    # (12 caracteres) e o aviso contam no limite.
    if detalhes:
        teto = limite - len(_montar(resumo, "")) - 12 - len("\n" + aviso)
        if teto > 0:
            cortado = detalhes[:teto].rstrip()
            # Não corta no meio de uma palavra.
            if " " in cortado:
                cortado = cortado.rsplit(" ", 1)[0]
            detalhes = cortado + "\n" + aviso
        else:
            detalhes = ""
        mensagem = _montar(resumo, detalhes)
        if len(mensagem) <= limite:
            return mensagem

    # 2) Sem detalhes, corta o resumo (título e ação ficam inteiros).
    detalhes = ""
    if resumo:
        teto = limite - len(_montar("", "")) - len(" " + aviso)
        if teto > 0:
            cortado = resumo[:teto].rstrip()
            if " " in cortado:
                cortado = cortado.rsplit(" ", 1)[0]
            resumo = cortado + " " + aviso
        else:
            resumo = ""
    mensagem = _montar(resumo, "")
    # Título + ação sozinhos acima do limite: devolve assim mesmo, sem
    # cortar nenhum dos dois (o chamador decide como enviar).
    return mensagem


def texto_ajuda() -> str:
    """Texto de ajuda com os comandos simples do dia a dia do Zeus.

    Um comando por linha, com o que ele faz em poucas palavras, em
    linguagem direta.
    """
    return "\n".join(
        [
            "Comandos do Zeus — é só escrever:",
            "",
            "zeus aprender — guarda uma informação nova na memória",
            "zeus estudar <tema> — estuda um tema e aprende sobre ele",
            "zeus evoluir <tema> — propõe uma melhoria sobre o tema",
            "zeus propostas — mostra as propostas esperando sua resposta",
            "zeus resumo <texto> — resume um texto em poucas frases",
            "zeus versao simples — reescreve a resposta em linguagem simples",
            "zeus ajuda — mostra esta lista de comandos",
        ]
    )


def checar_legibilidade(texto: str) -> dict:
    """Verifica se um texto está fácil de ler e diz o que melhorar.

    Sinaliza: frases com mais de 25 palavras, texto corrido longo sem
    quebras nem resumo, jargão técnico presente e falta de uma ação
    clara. A nota começa em 100 e cai conforme os problemas.

    Args:
        texto: o texto a verificar.

    Returns:
        {"nota": 0-100, "problemas": [str, ...], "sugestoes": [str, ...]}.
    """
    texto = (texto or "").strip()
    if not texto:
        return {
            "nota": 0,
            "problemas": ["Texto vazio."],
            "sugestoes": ["Escreva o texto antes de verificar."],
        }

    nota = 100
    problemas: list[str] = []
    sugestoes: list[str] = []
    frases = _dividir_frases(texto)
    palavras = _palavras(texto)

    # 1) Frases com mais de 25 palavras.
    longas = [f for f in frases if len(_palavras(f)) > _MAX_PALAVRAS_FRASE]
    if longas:
        problemas.append(
            "%d frase(s) com mais de %d palavras."
            % (len(longas), _MAX_PALAVRAS_FRASE)
        )
        sugestoes.append(
            "Quebre as frases longas em frases curtas, uma ideia por frase."
        )
        nota -= min(30, 8 * len(longas))

    # 2) Texto corrido longo sem quebras nem resumo.
    sem_quebras = "\n" not in texto
    sem_resumo = not texto.lower().lstrip().startswith("resumo")
    if sem_quebras and sem_resumo and len(texto) > 400:
        problemas.append(
            "Texto corrido e longo, sem quebras e sem resumo no começo."
        )
        sugestoes.append(
            "Comece com um resumo de 1 ou 2 linhas e separe os detalhes "
            "em linhas curtas."
        )
        nota -= 15

    # 3) Jargão técnico presente.
    encontrados = sorted(
        {termo for termo in _JARGAO if re.search(r"\b" + re.escape(termo) + r"\b", texto, re.IGNORECASE)}
    )
    if encontrados:
        problemas.append(
            "Jargão técnico presente: %s." % ", ".join(encontrados)
        )
        sugestoes.append(
            "Troque o jargão por palavras comuns (ex.: repositório vira "
            "pasta do projeto)."
        )
        nota -= min(20, 5 * len(encontrados))

    # 4) Falta de ação clara.
    if not _tem_verbo_acao(texto):
        problemas.append("Sem ação clara: o texto não diz o próximo passo.")
        sugestoes.append(
            "Termine com uma ação clara, como: responda, confirme ou revise."
        )
        nota -= 10

    # Texto muito curto também não precisa de resumo: não penaliza.
    if not problemas:
        sugestoes.append("Texto claro. Nada a melhorar.")

    return {
        "nota": max(0, min(100, nota)),
        "problemas": problemas,
        "sugestoes": sugestoes,
    }


if __name__ == "__main__":
    # Testes/demonstração: rodam sem rede e sem segredos.
    # python3 zeus_acessibilidade.py
    total = 0
    passaram = 0

    def _teste(nome: str, condicao: bool) -> None:
        global total, passaram
        total += 1
        if condicao:
            passaram += 1
            print("OK   - %s" % nome)
        else:
            print("FALHOU - %s" % nome)

    # 1) Resposta longa e corrida vira resumo + detalhes.
    longa = (
        "O Zeus aprendeu 12 fatos novos sobre o projeto ontem. "
        "A memória agora tem 340 fatos guardados no total. "
        "O próximo passo é revisar os fatos antigos e apagar os repetidos. "
        "Tudo foi salvo com sucesso e nada foi perdido."
    )
    clara = formatar_resposta_clara(longa, titulo="Zeus — atualização")
    _teste(
        "resposta corrida vira resumo + detalhes",
        clara.startswith("Zeus — atualização")
        and "Resumo:" in clara
        and "Detalhes:" in clara
        and "12 fatos" in clara,
    )
    _teste(
        "resposta estruturada preserva a estrutura",
        "Detalhes:" in formatar_resposta_clara("Ponto 1\nPonto 2\nPonto 3"),
    )
    _teste(
        "texto vazio não quebra",
        "Resumo:" in formatar_resposta_clara(""),
    )

    # 2) Versão simples de um texto com jargão.
    com_jargao = (
        "Para executar o deploy, ajuste a configuração do repositório "
        "antes de implementar a integração."
    )
    simples = versao_simples(com_jargao)
    _teste(
        "versão simples troca jargão por palavras comuns",
        "executar" not in simples.lower()
        and "repositório" not in simples.lower()
        and "pasta do projeto" in simples
        and "publicação" in simples,
    )
    _teste(
        "versão simples não inventa conteúdo",
        "ajuste" in simples and "criar" in simples,
    )
    _teste(
        "versão simples de texto vazio é vazia",
        versao_simples("") == "",
    )

    # 3) Resumo de um texto com 5+ frases.
    texto_5 = (
        "O Zeus é um assistente que aprende com a memória. "
        "Ontem ele guardou 12 fatos novos, incluindo 3 sobre o projeto Zeus. "
        "Danilo pediu para revisar os fatos antigos na segunda-feira. "
        "A memória agora tem 340 fatos guardados no Backblaze. "
        "O próximo passo é apagar os fatos repetidos. "
        "Responda CONFIRMAR para aprovar a limpeza da memória."
    )
    resumo = resumir_texto(texto_5, max_frases=3)
    _teste(
        "resumo tem as chaves certas",
        set(resumo) == {"resumo", "pontos", "acao"},
    )
    _teste(
        "resumo tem no máximo 3 frases",
        len(_dividir_frases(resumo["resumo"])) <= 3
        and len(resumo["pontos"]) <= 3,
    )
    _teste(
        "resumo traz frase com número",
        "12" in resumo["resumo"] or "340" in resumo["resumo"],
    )
    _teste(
        "ação é o próximo passo",
        "CONFIRMAR" in resumo["acao"] or "Responda" in resumo["acao"],
    )
    _teste(
        "resumo de texto vazio é vazio",
        resumir_texto("") == {"resumo": "", "pontos": [], "acao": ""},
    )

    # 4) Mensagem de Telegram acima do limite é cortada com aviso,
    #    sem perder título nem ação.
    detalhes_longos = "Detalhe importante. " * 200
    msg = formatar_mensagem_telegram(
        titulo="Zeus — Proposta 7",
        resumo="Melhorar a memória do Zeus.",
        detalhes=detalhes_longos,
        acao="Responda CONFIRMAR 7 para aprovar.",
        limite=400,
    )
    _teste(
        "telegram respeita o limite",
        len(msg) <= 400,
    )
    _teste(
        "telegram cortado traz aviso [continua...]",
        "[continua...]" in msg,
    )
    _teste(
        "telegram não perde título nem ação ao cortar",
        "ZEUS — PROPOSTA 7" in msg
        and "Responda CONFIRMAR 7 para aprovar." in msg,
    )
    _teste(
        "telegram curto não é cortado",
        "[continua...]" not in formatar_mensagem_telegram(
            "Título", "Resumo curto.", "Detalhe.", "Ação."
        ),
    )
    _teste(
        "telegram não usa asteriscos soltos",
        "*" not in formatar_mensagem_telegram(
            "Título", "Resumo.", "Detalhes.", "Ação."
        ),
    )

    # 5) Ajuda contém os 7 comandos.
    ajuda = texto_ajuda()
    comandos = [
        "zeus aprender",
        "zeus estudar <tema>",
        "zeus evoluir <tema>",
        "zeus propostas",
        "zeus resumo <texto>",
        "zeus versao simples",
        "zeus ajuda",
    ]
    _teste(
        "ajuda contém os 7 comandos",
        all(cmd in ajuda for cmd in comandos),
    )
    _teste(
        "ajuda tem um comando por linha",
        sum(1 for ln in ajuda.splitlines() if ln.startswith("zeus ")) == 7,
    )

    # 6) Legibilidade sinaliza frase de 30+ palavras e texto corrido.
    frase_30 = " ".join(["palavra"] * 32) + "."
    legivel = checar_legibilidade(frase_30 + " " + longa)
    _teste(
        "legibilidade sinaliza frase de 30+ palavras",
        any("mais de 25 palavras" in p for p in legivel["problemas"]),
    )
    corrido = " ".join(["O Zeus aprendeu coisas novas todos os dias."] * 30)
    leg_corrido = checar_legibilidade(corrido)
    _teste(
        "legibilidade sinaliza texto corrido longo",
        any("corrido" in p for p in leg_corrido["problemas"]),
    )
    _teste(
        "legibilidade sinaliza jargão",
        any("Jargão" in p for p in checar_legibilidade(
            "Execute o deploy no repositório."
        )["problemas"]),
    )
    _teste(
        "legibilidade sinaliza falta de ação",
        any("ação clara" in p for p in checar_legibilidade(
            "O céu está azul hoje."
        )["problemas"]),
    )
    _teste(
        "nota fica entre 0 e 100 e cai com problemas",
        0 <= legivel["nota"] < 100
        and checar_legibilidade("Responda sim para confirmar. Olá!")["nota"] == 100,
    )
    _teste(
        "legibilidade de texto vazio não quebra",
        checar_legibilidade("")["nota"] == 0,
    )

    print("\n%d/%d testes passaram." % (passaram, total))
    if passaram != total:
        raise SystemExit(1)

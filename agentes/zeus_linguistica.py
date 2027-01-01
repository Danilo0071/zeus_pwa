"""Linguistica do Zeus (Hefesto d80f4271, 01/01/2027).

Objetivo Danilo: entender conversa natural longa como a Muse, objetivo
das 100 perguntas. O erro historico: frase longa com contexto, condicao,
excecao, referencia e varias intencoes juntas caia numa palavra-chave ou
numa intencao unica, e o resto (restricao, sequencia, correcao) se perdia.

Este modulo NAO decide ferramenta nem toca trade/memoria: ele DECOMPOE o
pedido em estrutura que o interpretador/LLM recebe pronta:
- intencoes[] na ordem (multi-intencao, nao uma so)
- sequencia[] (depois/entao/antes/finalmente, fila composta)
- condicoes[] (se/quando/caso), excecoes[] (menos/exceto/salvo)
- restricoes[] (sem/nao/nunca + o que nao fazer; nunca vira negacao do pedido)
- referencias[] (isso/ele/depois/nome citado) p/ resolver pelo historico
- continuacao: explica/repete/releia mantendo o mesmo assunto
- correcao/mudanca de ideia: valor novo manda, antigo vira registro
- ensinar/recuperar memoria (procedimento/preferencia) sem apagar nada
- pergunta_embutida: o que de fato ele quer saber/fazer no fim da frase

Puro, sem rede, sem estado. Quem executa continua sendo o servidor.
"""
import re, unicodedata

def _n(t):
    t = unicodedata.normalize("NFKD", (t or "").lower())
    return "".join(c for c in t if not unicodedata.combining(c))

# dominio -> sinais de SENTIDO (verbo+objeto), nunca palavra magica unica
_DOMINIOS = [
    ("spotify", r"\b(toca|tocar|tocando|musica|musicas|spotify|playlist|curtidas|artista|dupla|faixa|faixas|album|pagode|sertanejo|rock nacional|flash ?dance)\b"),
    ("clima", r"\b(clima|previsao do tempo|vai chover|chuva|guarda-?chuva|temperatura|quantos graus|vento|moto)\b.*\b(hoje|amanha|semana|tarde|hora|ipatinga|belo horizonte)?\b"),
    ("trade_leitura", r"\b(trade|saldo|vagas? de tres|posicao aberta|plano armado|gates|meta do dia)\b"),
    ("codigo_criar", r"\b(cria|criar|implementa|implementar|escreve|escrever|faz um script|programa que|funcao que|pagininha|script que|documentacao tecnica|ordenar uma lista|testa o exemplo)\b"),
    ("codigo_corrigir", r"\b(corrige|corrigir|refatora|refatorar|reescreve|loop infinito|quebra quando|erro|testes automatizados|validador|fila de tarefas|registro de erros|numeros magicos|apaga o errado)\b"),
    ("arquivo_dados", r"\b(planilha|csv|arquivo de texto|documento|relatorio|lista de compras|contatos|ata de reuniao|e-mail profissional|receita|roteiro de viagem|faq|perguntas e respostas)\b"),
    ("memoria", r"\b(guarda|guardar|lembra|lembrar|aprende|aprender|procedimento|preferencia|apelido|regra de bolso|o que voce guardou|resumo do que)\b"),
    ("busca_web", r"\b(pesquisa|pesquisar|busca|buscar|procura|procurar|compara|comparar|confere|conferir|fonte oficial|internet|navegador|abre a pagina|entra no site|noticias?|materia)\b"),
    ("melhor_preco", r"\b(melhor preco|menor preco|mais barato|mais barata|onde (?:ta|esta) mais barato)\b"),
    ("aluguel_local", r"\b(aluguel|alugueis|alugar|casa terrea|sem escada|betania|vagalume)\b"),
    ("calculo", r"\b(calcula|calcular|quanto da|quanto valem|simula|simular|juros|financiamento|orcamento|cotacao)\b"),
    ("planejamento", r"\b(plano|planeja|monta|organiza|semana|estudos|treino|emergencia|juntar|guardando todo mes)\b"),
    ("seguranca", r"\b(golpe|codigo de verificacao|investimento que promete|dobrar o dinheiro|sinais de golpe|link (?:suspeito|estranho|de golpe))\b"),
    ("hora", r"\b(que horas|dia da semana|quantos dias faltam|data de hoje)\b"),
    ("conversa", r"\b(explica|entender|o que voce acha|opiniao|conversa|historia)\b"),
]

_CONTINUACAO = [
    ("explicar_simples", r"\b(nao entendi( direito)?|me explica|explica (melhor|de novo|mais simples)|nao ficou claro)\b"),
    ("repetir", r"\b(me fala de novo|fala de novo|repete|repetir|diz de novo)\b"),
    ("reler", r"\b(releia|reler|le de novo|leia de novo|o que voce falou)\b"),
]

def decompor(texto, contexto=None):
    t = (texto or "").strip(); n = _n(t)
    ctx = contexto if isinstance(contexto, dict) else {}
    if not n:
        return {"vazio": True, "intencoes": [], "sequencia": [], "condicoes": [],
                "excecoes": [], "restricoes": [], "referencias": [],
                "continuacao": "", "correcao": "", "ensinar": False,
                "recuperar": False, "pergunta_embutida": "", "longa": False}
    # intencoes na ordem em que aparecem na frase (multi-intencao)
    achadas = []
    for nome, padrao in _DOMINIOS:
        m = re.search(padrao, n)
        if m:
            achadas.append((m.start(), nome))
    intencoes = [nome for _, nome in sorted(achadas)]
    # sequencia: segmentos separados por depois/entao/antes/finalmente
    sequencia = []
    if re.search(r"\b(depois|em seguida|entao|antes|finalmente|por fim|volta pra|volta para)\b", n):
        partes = re.split(r"\b(?:depois(?: que)?|em seguida|entao|finalmente|por fim)\b", t, flags=re.I)
        sequencia = [p.strip(" ,.;") for p in partes if len(p.strip()) > 3][:6]
    condicoes = [m.group(0).strip() for m in re.finditer(
        r"\b(se|quando|caso)\b[^,.;]{4,90}", n)][:4]
    excecoes = [m.group(0).strip() for m in re.finditer(
        r"\b(menos quando|exceto|salvo|a nao ser que|menos se)\b[^,.;]{3,90}", n)][:4]
    # restricoes: sem/nao/nunca + verbo; NUNCA negacao do pedido inteiro
    restricoes = [m.group(0).strip() for m in re.finditer(
        r"\b(sem|nunca|nem|nao)\s+(?:\w+\s+){0,3}\w+[^,.;]{0,30}", n)
        if not re.match(r"\b(nao|sem)\s+(entendi|quero|quero gastar a toa nem|faz sentido|acumula)", m.group(0))][:6]
    referencias = sorted(set(re.findall(
        r"\b(isso|aquilo|disso|daquilo|ele|ela|esse|essa|esses|essas|o mesmo|a mesma|depois|antes)\b", n)))
    continuacao = ""
    for nome, padrao in _CONTINUACAO:
        if re.search(padrao, n):
            continuacao = nome; break
    correcao = ""
    m = re.search(r"\b(mudei de ideia|corrijo|correcao|na verdade|troca (?:a|o|para)|em vez de|nao e .{2,40},? e)\b[^.;]{0,90}", n)
    if m:
        correcao = m.group(0).strip()
    ensinar = bool(re.search(r"\b(vou te ensinar|te ensino|guarda (?:isso|que|uma|o|a)|lembra que|aprende com|aprende um|eu prefiro)\b", n))
    recuperar = bool(re.search(r"\b(o que (?:faltava|voce guardou)|lembra do|usa o nome|sem eu repetir|com outras palavras|releia o que|le de volta)\b", n))
    # pergunta embutida: ultima clausula interrogativa/imperativa
    clausulas = [c.strip() for c in re.split(r"[.;]", t) if c.strip()]
    pergunta = clausulas[-1] if clausulas else t
    return {"vazio": False, "intencoes": intencoes, "sequencia": sequencia,
            "condicoes": condicoes, "excecoes": excecoes,
            "restricoes": restricoes, "referencias": referencias,
            "continuacao": continuacao, "correcao": correcao,
            "ensinar": ensinar, "recuperar": recuperar,
            "pergunta_embutida": pergunta[:300],
            "longa": len(n.split()) >= 18,
            "multi": len(intencoes) >= 2}

def bloco_prompt(texto, contexto=None):
    """Bloco curto p/ interpretador/LLM: estrutura, nao ordem nova."""
    d = decompor(texto, contexto)
    if d["vazio"]:
        return ""
    linhas = ["LINGUISTICA (estrutura do pedido do Danilo, respeite tudo):"]
    if d["intencoes"]:
        linhas.append("- intencoes na ordem: " + " -> ".join(d["intencoes"]))
    if d["sequencia"]:
        linhas.append("- sequencia pedida: " + " | depois: ".join(d["sequencia"]))
    if d["condicoes"]:
        linhas.append("- condicoes: " + "; ".join(d["condicoes"]))
    if d["excecoes"]:
        linhas.append("- excecoes (valem acima da regra): " + "; ".join(d["excecoes"]))
    if d["restricoes"]:
        linhas.append("- restricoes (nao e negacao do pedido, e limite): " + "; ".join(d["restricoes"]))
    if d["referencias"]:
        linhas.append("- referencias p/ resolver pelo historico: " + ", ".join(d["referencias"]))
    if d["continuacao"]:
        linhas.append("- CONTINUACAO " + d["continuacao"] + ": mesmo assunto da resposta anterior, nao troca a resposta")
    if d["correcao"]:
        linhas.append("- CORRECAO/mudanca: " + d["correcao"] + " (valor novo manda; confirma o que mudou)")
    if d["ensinar"]:
        linhas.append("- ENSINAR: guarda o procedimento/preferencia e le de volta; nao apaga o que ja aprendeu")
    if d["recuperar"]:
        linhas.append("- RECUPERAR: usa o guardado sem Danilo repetir; se nao foi dito, diz que nao foi dito")
    linhas.append("- responde o pedido inteiro, todas as intencoes, na ordem; nao para na primeira palavra-chave")
    return "\n".join(linhas)

def resposta_continuacao(texto, contexto=None):
    """explica/repete/releia: mesma resposta anterior, sem LLM trocar."""
    d = decompor(texto, contexto)
    if not d["continuacao"]:
        return None
    ctx = contexto if isinstance(contexto, dict) else {}
    anterior = ""
    for item in reversed(ctx.get("ultimas") or []):
        if isinstance(item, dict):
            de = str(item.get("de") or item.get("papel") or item.get("role") or "").lower()
            if de in ("zeus", "assistant", "bot", "model") and str(item.get("texto") or "").strip():
                anterior = str(item["texto"]).strip(); break
    if not anterior:
        return {"resposta": "Danilo, nao tenho a resposta anterior aqui pra repetir. Me fala o assunto que eu respondo de novo, sem inventar.",
                "acao": "continuacao_sem_anterior", "fonte": "linguistica"}
    if d["continuacao"] == "reler":
        return {"resposta": anterior, "acao": "continuacao_reler", "fonte": "linguistica"}
    if d["continuacao"] == "repetir":
        return {"resposta": anterior, "acao": "continuacao_repetir", "fonte": "linguistica"}
    frases = [f.strip() for f in re.split(r"(?<=[.!?])\s+", anterior) if f.strip()]
    simples = " ".join(frases[:3])
    return {"resposta": "Explicando mais simples, Danilo: " + simples,
            "acao": "continuacao_explicar", "fonte": "linguistica"}

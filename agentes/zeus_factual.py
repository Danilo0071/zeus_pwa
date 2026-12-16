"""Roteador factual/atual do Zeus (ordem Danilo 16/12).

Pergunta factual ou atual em linguagem normal, SEM palavra magica,
nao pode cair na LLM generica dizendo "sem acesso a internet":
roteia automatico para os alimentadores reais antes da LLM —
clima vai para zeus_clima (Open-Meteo), o resto vai para
zeus_pesquisa_fonte (item 9: motores + fonte conferida com link,
trecho do corpo e hash). Se a fonte falhar, a resposta diz que
tentou, com motores e erro exato — nunca "bloqueador sem internet".

Conversa, opiniao e pedido de codigo NAO forcam busca: devolve
None e o fluxo normal segue.
"""
import re
import unicodedata


def _norm(texto):
    t = unicodedata.normalize("NFKD", str(texto or ""))
    t = "".join(c for c in t if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", t.lower()).strip()


# Nunca busca: opiniao, codigo, conversa, criacao.
_SEM_BUSCA = (
    "o que voce acha", "sua opiniao", "na sua opiniao", "voce prefere",
    "escreve um codigo", "escreva um codigo", "cria um codigo",
    "crie um codigo", "faz um codigo", "faca um codigo", "programa em",
    "corrige esse codigo", "corrija esse codigo", "debug", "refatora",
    "escreve um poema", "escreva um poema", "conta uma piada",
    "conte uma piada", "inventa uma historia", "cria uma historia",
    "como voce esta", "tudo bem", "bom dia", "boa tarde", "boa noite",
    "quem e voce", "seu nome",
)

# Sinais fortes de factual/atual: qualquer um roteia.
_FORTES = (
    "sensacao termica", "previsao do tempo", "vai chover", "ta chovendo",
    "cotacao", "preco do", "preco da", "preco de", "quanto esta",
    "quanto ta", "quanto custa hoje", "qual o valor", "qual valor",
    "taxa selic", "selic hoje", "dolar hoje", "euro hoje",
    "bitcoin hoje", "bitcoin agora", "noticia", "noticias",
    "quem ganhou", "quem venceu", "resultado do jogo",
    "placar", "ultimas noticias", "aconteceu hoje",
    "pesquisa na internet", "pesquise na internet", "busca na internet",
    "busque na internet", "procura na internet", "traga a fonte",
    "com fonte", "fonte conferida",
)

# Marcador temporal + pergunta = factual atual.
_TEMPORAIS = ("hoje", "agora", "atualmente", "neste momento",
              "essa semana", "este ano", "ultimo", "ultima", "recente")
_PERGUNTA = ("qual", "quanto", "quantos", "quem", "quando", "onde",
             "como esta", "como ta", "o que aconteceu", "me diz",
             "me fala", "sabe")


def eh_factual_atual(texto):
    n = _norm(texto)
    if len(n) < 8:
        return False
    if any(s in n for s in _SEM_BUSCA):
        return False
    if any(f in n for f in _FORTES):
        return True
    if any(t in n for t in _TEMPORAIS) and any(p in n for p in _PERGUNTA):
        return True
    return False


def _consulta(texto):
    """Limpa a frase para virar consulta de busca."""
    t = str(texto or "").strip()
    t = re.sub(r"^(zeus|oi|ola)[,!\s]+", "", t, flags=re.I)
    t = re.sub(r"\b(pesquisa|pesquise|busca|busque|procura|procure)"
               r"(\s+na\s+internet)?\b[:\s]*", "", t, flags=re.I)
    t = t.strip(" ?.!\"'`")
    return " ".join(t.split()[:14]) or str(texto or "").strip()


def responder(texto, pesquisar=None, formatar=None):
    """None = conversa normal. Texto = resposta factual com fonte
    ou falha honesta com motores/erro (nunca 'sem internet')."""
    if not eh_factual_atual(texto):
        return None
    # Alimentador clima primeiro (numero direto, sem busca generica).
    try:
        from agentes import zeus_clima as _clima
        resp = _clima.responder(texto)
        if resp is not None:
            return resp
    except Exception:
        pass
    consulta = _consulta(texto)
    try:
        if pesquisar is None or formatar is None:
            from agentes import zeus_pesquisa_fonte as _pf
            pesquisar = pesquisar or _pf.pesquisar_com_fonte
            formatar = formatar or _pf.formatar
        res = pesquisar(consulta)
    except Exception as exc:  # noqa: BLE001 - erro exato, sem inventar
        return ("🔎 Tentei buscar %r nos motores do Zeus e a busca "
                "quebrou: %s. Não vou inventar resposta — tenta de "
                "novo em instantes." % (consulta, type(exc).__name__))
    if isinstance(res, dict) and res.get("ok"):
        return formatar(res)
    # Falha honesta: tentou, motores e erro exato (formatar ja traz).
    try:
        detalhe = formatar(res)
    except Exception:
        detalhe = "Erro exato: %s" % (
            (res or {}).get("erro") or "sem detalhe")
    return ("🔎 Busquei %r nos motores do Zeus, mas nenhuma fonte "
            "conferiu agora. Não vou inventar número.\n%s"
            % (consulta, detalhe))

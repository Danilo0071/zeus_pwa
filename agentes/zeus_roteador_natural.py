# -*- coding: utf-8 -*-
"""ZEUS :: ROTEADOR NATURAL RAPIDO (v89) — modulo puro, sem LLM e sem rede.

POR QUE EXISTE (pesquisa 27/12/2026):
A literatura e os benchmarks de 2026 apontam o roteador hibrido:
(1) rota rapida local (< 1 ms, sem LLM) para intencoes conhecidas e bem
    representadas, com limiar de similaridade E margem sobre a 2a leitura;
(2) na duvida, LLM com JSON estruturado validado (cadeia NVIDIA primeiro);
(3) sem margem ou fora do catalogo: pergunta curta, confirmacao ou
    recusa honesta — nunca acao.

A rota rapida usa top-2 real (score do topo x score da segunda intencao).
Sem os dois criterios (score >= LIMIAR_SCORE e margem >= MARGEM_MIN),
devolve None e a decisao segue para o B2/LLM. Negacao NUNCA roteia para
acao. A rota nao aprende e nao grava nada no B2.

Nenhuma chave, nenhuma rede, nenhuma dependencia externa.
"""

import re
import unicodedata

VERSAO = "v89-roteador-natural"

LIMIAR_SCORE = 0.62      # similaridade minima com um prototipo de intencao
MARGEM_MIN = 0.12        # top-1 menos top-2 precisa ser >= isso
EXECUTAR_A_PARTIR = 0.85  # confianca mapeada que executa sem confirmar

PROVENIENCIA = "roteador_rapido"

# Prototipos PT-BR falados (normalizados, sem acento).
# "conversa" e "clarificacao" ficam FORA: conversa livre precisa do LLM.
PROTOTIPOS = {
    "hora": (
        "que horas sao", "que hora e agora", "me fala as horas",
        "horas agora", "que dia e hoje", "qual a data de hoje",
        "data de hoje", "dia da semana",
    ),
    "clima": (
        "como ta o clima", "como esta o tempo", "vai chover hoje",
        "vai chover amanha", "previsao do tempo em ipatinga",
        "temperatura agora em ipatinga", "como ta o tempo em ipatinga",
        "faz calor hoje", "faz frio hoje", "clima amanha",
        "como ta o tempo", "temperatura hoje",
    ),
    "identidade": (
        "quem e voce", "quem sou eu", "me fala quem voce e",
        "qual seu nome", "voce e quem", "o que voce e",
    ),
    "trade": (
        "como ta o trade", "qual o saldo", "tamo ganhando",
        "como ta a conta", "quanto tem na demo", "pnl do dia",
        "tem posicao aberta", "como ta a meta do dia", "saldo da demo",
    ),
    "memoria_salvar": (
        "guarda isso", "anota isso", "memoriza esse detalhe",
        "lembra disso", "pode memorizar", "nao esquece esse fato",
        "anota esse detalhe", "guarda esse fato",
    ),
    "memoria_listar": (
        "o que voce guardou", "o que voce lembra sobre mim",
        "mostra o que aprendeu", "o que voce sabe de mim",
        "o que voce guardou sobre mim ate agora",
        "lembra o que eu te falei",
    ),
    "lembrete": (
        "me lembra de ligar amanha", "me avisa quando",
        "me recorda de", "nao deixa eu esquecer",
        "me lembra de pagar a conta", "me avisa quando o trade bater a meta",
    ),
    "pesquisa_local": (
        "quanto custa alianca de ouro em ipatinga",
        "onde comprar celular em ipatinga",
        "pesquisa preco de joalheria em ipatinga",
        "onde tem alianca parcelada em ipatinga",
        "melhor lugar para comprar alianca em ipatinga",
        "onde divide mais vezes com menos juros",
    ),
    "busca": (
        "pesquisa na internet", "procura na web", "busca isso pra mim",
        "pesquisa isso", "da uma buscada", "quero saber sobre",
    ),
    "noticia": (
        "quais as noticias de hoje", "o que ta pegando no mercado",
        "ultimas noticias", "o que ta acontecendo", "noticias de hoje",
    ),
    "spotify": (
        "toca uma musica", "coloca uma musica no spotify",
        "pausa a musica", "aumenta o volume", "curti uma musica",
        "proxima musica", "toca aquela playlist",
    ),
    "tiktok": (
        "meus videos no tiktok", "como ta meu tiktok", "postar no tiktok",
        "curtidas do meu video", "meu video no tiktok",
    ),
    "github": (
        "meus repositorios do github", "como ta o github",
        "meus commits", "issues do github",
    ),
    "google": (
        "meus emails", "minha agenda de hoje", "gmail",
        "tenho compromisso hoje", "minha agenda",
    ),
    "slack": (
        "manda mensagem no slack", "canal do slack",
        "le as mensagens do slack", "posta no slack",
    ),
    "pausar_trade": (
        "pausa as entradas do robo", "para de entrar no trade",
        "pausa o trade", "para o robo",
    ),
    "retomar_trade": (
        "volta o trade", "retoma as entradas", "liga o trade de novo",
        "volta a entrar no trade",
    ),
}

_PARADAS = {
    "de", "da", "do", "das", "dos", "a", "o", "as", "os", "em", "no",
    "na", "nas", "nos", "pra", "para", "que", "qual", "quais", "um",
    "uma", "uns", "umas", "e", "ta", "esta", "tem", "voce", "eu",
    "isso", "com", "por", "favor", "ai", "la", "meu", "minha", "seu",
    "sua", "aqui", "agora", "so", "ja",
}

_ACAO_SENSIVEL = ("pausar_trade", "retomar_trade")

# Produtos conhecidos da pesquisa local (mantem o modulo independente).
_PRODUTOS = (
    "joalheria", "joalherias", "alianca", "aliancas", "ouro", "prata",
    "anel", "brinco", "relogio", "celular", "telefone", "loja", "mercado",
    "farmacia", "oficina", "mecanica", "restaurante", "hotel", "pizzaria",
    "gas", "material de construcao", "peca", "aparelho", "movel",
    "colchao", "oculos", "tenis", "roupa", "servico", "pneu", "bateria",
)
_CRITERIOS = (
    "parcelado", "parcelada", "parcelar", "parcelas", "vezes", "juros",
    "sem juros", "mais barato", "mais em conta", "melhor preco",
    "melhor lugar", "onde comprar", "promocao", "desconto",
    "financiamento", "orcamento", "quanto custa", "preco", "valor",
)


def _sem_acento(texto):
    t = unicodedata.normalize("NFKD", str(texto or ""))
    return "".join(c for c in t if not unicodedata.combining(c))


def _norm(texto):
    t = _sem_acento(texto).lower()
    t = re.sub(r"[?.!,;:]+$", "", t.strip())
    return re.sub(r"\s+", " ", t).strip()


def _features(texto):
    """(tokens de conteudo, trigramas de caracteres) — calculado 1x."""
    n = _norm(texto)
    tokens = frozenset(t for t in re.findall(r"[a-z0-9]+", n)
                       if t not in _PARADAS and len(t) > 1)
    s = " " + n + " "
    tris = frozenset(s[i:i + 3] for i in range(max(0, len(s) - 2)))
    return tokens, tris


def _compilar(prototipos):
    mapa = prototipos if isinstance(prototipos, dict) else PROTOTIPOS
    saida = []
    for intencao, frases in mapa.items():
        for p in frases:
            toks, tris = _features(p)
            saida.append((str(intencao), toks, tris, p))
    return saida


_PADRAO_COMPILADO = _compilar(PROTOTIPOS)
_CACHE = {}


def _compilado(prototipos=None):
    if prototipos is None:
        return _PADRAO_COMPILADO
    if not isinstance(prototipos, dict):
        return _PADRAO_COMPILADO
    chave = id(prototipos)
    item = _CACHE.get(chave)
    if item is None or item[0] is not prototipos:
        item = (prototipos, _compilar(prototipos))
        _CACHE[chave] = item
    return item[1]


def _similaridade_feat(ct, ctris, pt, ptris):
    """0..1: conteudo em comum (0.7) + trigramas de caracteres (0.3).

    Trigramas toleram erro de voz/escrita ("joaleria", "praminha").
    """
    if ct and pt:
        inter = len(ct & pt)
        token = (2.0 * inter / (len(ct) + len(pt))) if inter else 0.0
    else:
        token = 0.0
    inter_tri = len(ctris & ptris)
    tri = (inter_tri / ((len(ctris) * len(ptris)) ** 0.5)
           if inter_tri else 0.0)
    return 0.7 * token + 0.3 * tri


def _ranking(texto, prototipos=None):
    ct, ctris = _features(texto)
    melhores = {}
    for intencao, pt, ptris, p in _compilado(prototipos):
        s = _similaridade_feat(ct, ctris, pt, ptris)
        atual = melhores.get(intencao)
        if atual is None or s > atual[0]:
            melhores[intencao] = (s, p)
    ranking = [(k, round(v[0], 4), v[1]) for k, v in melhores.items()
               if v[0] > 0]
    ranking.sort(key=lambda x: x[1], reverse=True)
    return ranking


def pontuar(texto, prototipos=None):
    """Ranking [(intencao, score, prototipo)] do melhor prototipo por intencao."""
    return _ranking(texto, prototipos)


def _negada(texto):
    return bool(re.search(r"\b(nao|nunca|jamais|nem)\b", _norm(texto)))


def _confianca(score):
    """Mapeia similaridade em confianca da politica (0.60 a 0.95)."""
    base = 0.60 + (float(score) - LIMIAR_SCORE) * 1.20
    return round(max(0.0, min(0.95, base)), 2)


def _entidades(texto, intencao, lexico):
    lex = lexico if isinstance(lexico, dict) else {}
    n = _norm(texto)
    ent = {}
    for campo in ("lugar", "aparelho", "comodo"):
        for valor in (lex.get(campo) or []):
            v = _norm(valor)
            if v and re.search(r"\b" + re.escape(v) + r"\b", n):
                ent[campo] = str(valor)
                break
    if re.search(r"\bdepois de amanha\b", n):
        ent["data_offset"] = 2
    elif re.search(r"\bamanha\b", n):
        ent["data_offset"] = 1
    elif re.search(r"\bhoje\b", n):
        ent["data_offset"] = 0
    if intencao == "identidade":
        ent["alvo"] = "danilo" if re.search(
            r"\b(quem sou eu|meu nome|eu sou|danilo)\b", n) else "zeus"
    if intencao == "pesquisa_local":
        for p in _PRODUTOS:
            if re.search(r"\b" + re.escape(p) + r"\b", n):
                ent["produto"] = p
                break
        for c in _CRITERIOS:
            if re.search(r"\b" + re.escape(c) + r"\b", n):
                ent["criterio"] = c
                break
    if intencao in ("busca", "noticia", "pesquisa_local",
                    "memoria_salvar", "lembrete"):
        ent["consulta"] = str(texto or "").strip()[:160]
    return ent


def _diagnosticar_de(ranking, texto, limiar, margem):
    if not ranking:
        return {"rotou": False, "motivo": "sem sinal",
                "top": "", "score": 0.0, "segunda": "", "score2": 0.0,
                "margem": 0.0}
    top, score = ranking[0][0], ranking[0][1]
    segunda, score2 = (ranking[1][0], ranking[1][1]) if len(ranking) > 1 \
        else ("", 0.0)
    m = round(score - score2, 4)
    if _negada(texto):
        return {"rotou": False, "motivo": "negacao", "top": top,
                "score": score, "segunda": segunda, "score2": score2,
                "margem": m}
    if score < limiar:
        return {"rotou": False, "motivo": "baixo sinal", "top": top,
                "score": score, "segunda": segunda, "score2": score2,
                "margem": m}
    if m < margem:
        return {"rotou": False, "motivo": "ambiguo", "top": top,
                "score": score, "segunda": segunda, "score2": score2,
                "margem": m}
    return {"rotou": True, "motivo": "rota rapida", "top": top,
            "score": score, "segunda": segunda, "score2": score2,
            "margem": m}


def diagnosticar(texto, prototipos=None, limiar=LIMIAR_SCORE,
                 margem=MARGEM_MIN):
    """Por que roteou ou nao roteou (para log/teste, sem segredo)."""
    return _diagnosticar_de(_ranking(texto, prototipos), texto, limiar,
                            margem)


def rotar_detalhado(texto, lexico=None, prototipos=None,
                    limiar=LIMIAR_SCORE, margem=MARGEM_MIN):
    """Uma passada so: {"dados": rota|None, "diag": diagnostico}."""
    try:
        n = _norm(texto)
        if len(n) < 3:
            return {"dados": None, "diag": {
                "rotou": False, "motivo": "frase curta", "top": "",
                "score": 0.0, "segunda": "", "score2": 0.0, "margem": 0.0}}
        ranking = _ranking(texto, prototipos)
        diag = _diagnosticar_de(ranking, texto, limiar, margem)
        if not diag.get("rotou"):
            return {"dados": None, "diag": diag}
        intencao, score = ranking[0][0], ranking[0][1]
        alternativas = [{"intencao": nome, "confianca": _confianca(s)}
                        for nome, s, _p in ranking[1:3]]
        dados = {
            "intencao": intencao,
            "confianca": _confianca(score),
            "entidades": _entidades(texto, intencao, lexico),
            "ambiguidades": [],
            "texto_corrigido": n,
            "alternativas": alternativas,
            "proveniencia": PROVENIENCIA,
        }
        return {"dados": dados, "diag": diag}
    except Exception:
        return {"dados": None, "diag": {"rotou": False, "motivo": "erro"}}


def rotar(texto, lexico=None, prototipos=None, limiar=LIMIAR_SCORE,
          margem=MARGEM_MIN):
    """Rota rapida local. Devolve dados no schema v87 ou None (vai ao LLM).

    Nunca levanta excecao. Negacao, baixo sinal e ambiguidade devolvem
    None: quem chama decide (LLM -> confirmar/perguntar/recusar).
    """
    return rotar_detalhado(texto, lexico, prototipos, limiar, margem)["dados"]

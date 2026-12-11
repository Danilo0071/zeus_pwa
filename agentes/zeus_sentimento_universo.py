"""Universo + eventos por moeda para o sentimento do trader Zeus (pt-BR).

Desenho (ordem do Danilo, 11/12/2026): o sentimento tem que cobrir
TODAS as criptomoedas da Binance (nao so o leque e nao so majors) e
trazer, POR MOEDA, eventos que possam mudar o preco ANTES do
movimento — ataque, hack, compra demais, venda demais de alguma bolsa
grande, baleia movimentando — para o grupo (analista + Muse) decidir
se entra ou nao, se arma a posicao ou nao, em compra ou venda, long
ou short.

O que muda em relacao ao `zeus_sentimento.py` de hoje:
  * Universo: a lista de moedas vem do `exchangeInfo` da Binance
    (todos os pares USDT de futuros, status TRADING, perpétuos) em
    vez do mapa fixo de majors + feeds generalistas. Qualquer moeda
    listada pode virar evento — nao so BTC/ETH/SOL/BNB.
  * Fontes de evento por moeda (todas gratuitas, sem chave, sem
    estourar o Tavily — consulta por moeda no Tavily NAO cabe no
    free tier de 1.000/mes e nao e usada aqui):
      - Anuncios da Binance (endpoint CMS do proprio site,
        `bapi/composite/v1/public/cms/article/list/query`, 1 chamada
        por varredura; catalogos 48 listagem, 49 noticias, 161
        delistagem). Fonte oficial, por moeda, com titulo e data.
        AVISO: o endpoint e o BAPI interno do site (nao e um
        endpoint publico documentado da Binance) — se ele cair, a
        coleta segue so com as outras fontes (fail-open) e o fato
        fica registrado em `fontes_falha`.
      - Hacks (DeFiLlama, `https://api.llama.fi/hacks`, gratis, sem
        chave; 1 chamada/hora no maximo, filtrado por data). A data
        e diaria (granularidade de dia), por isso a janela e 48h.
      - Fluxo/baleia (proxy, nao fato): variacao do Open Interest
        + desequilibrio taker compra/venda, via endpoints publicos
        de futuros da Binance (`openInterestHist` e
        `takerBuySellVol`, sem chave). So para uma watchlist
        pequena (os pares do leque, passados pelo bot) — cobrir os
        ~400 pares com 2 chamadas cada nao cabe numa varredura.
  * Filtro de relevancia (para nao virar spam): so vira evento o
    item que (a) nomeia uma moeda especifica do universo, (b) tem
    tipo de evento acionavel (listagem, delistagem, seguranca,
    fluxo_baleia, queima_token, parceria, upgrade, lancamento_ia,
    vazamento_dados — nunca "outro"), (c) e fresco (anuncio 6h,
    hack 48h, fluxo 1h) e (d) passa dedup por chave estavel
    ("PAR|4 palavras", o mesmo desenho de `_chave_boato_str`).
  * Formato: cada evento e
    ``{par, tipo_evento, direcao_esperada, fonte, ts, confianca,
    titulo, url}``. `direcao_esperada` e "long" ou "short".
    `confianca` e 0-100: anuncio oficial 90, hack 75, fluxo
    (proxy) 60, boato = probabilidade estimada, noticia
    confirmada por palavra-chave 70.

Regras que NAO mudam: boato >= 60% continua sendo fato (fator 1,0);
o sentimento nunca veta sozinho, nunca cria entrada, nunca muda
limiar/tamanho/stop/alavancagem/loss cap. Tudo aqui e best-effort:
falha de fonte vira registro em `fontes_falha` e a varredura segue
(fail-open). Nenhuma noticia ou sentimento sem fonte: cada evento
guarda fonte + titulo + horario.

Uso (o bot chama pela `zeus_sentimento.py`, que importa este modulo
com `try/except` e segue sem eventos se ele faltar):
  * `construir_universo(http_get, cache, agora)` -> (universo, erro)
  * `coletar_eventos(http_get, universo, pares_fluxo, agora, ja_vistos)`
    -> (eventos, resumo_fontes)
  * `registrar_eventos_vivos(eventos, agora)` /
    `ultimos_eventos_vivos(max_idade_s, agora)` -> eventos frescos
    para o job `vigia_sugestao` (o vigia le, o bot anexa ao job).
  * `lote_fora_do_leque(registros, pares_leque, agora)` -> lote
    fora do leque com probabilidade, para o job `sentimento_lote`.

Modulo puro (stdlib + `requests` opcional): nao importa nada do
repo, para poder ser testado sozinho com dados mockados.
"""

import json
import re
import time

try:
    import requests as _requests
except Exception:
    _requests = None

try:
    from urllib.request import Request as _UrlRequest
    from urllib.request import urlopen as _urlopen
    from urllib.parse import urlencode as _urlencode
except Exception:
    _UrlRequest = None
    _urlopen = None
    _urlencode = None

BINANCE_FAPI = "https://fapi.binance.com"
BINANCE_CMS_URL = ("https://www.binance.com/bapi/composite/v1/public/"
                   "cms/article/list/query")
LLAMA_HACKS_URL = "https://api.llama.fi/hacks"

UNIVERSO_CACHE_TTL_SEG = 6 * 3600    # exchangeInfo: 1x/6h basta
HACKS_CACHE_TTL_SEG = 3600           # /hacks devolve o historico todo
JANELA_ANUNCIO_SEG = 6 * 3600        # anuncio pesa 6h (igual a noticia)
JANELA_HACK_SEG = 48 * 3600          # hack: data diaria, janela 48h
JANELA_FLUXO_SEG = 3600              # fluxo: calculado na hora (1h)
EVENTOS_MAX = 10                     # teto de eventos por varredura
FLUXO_WATCH_MAX = 6                  # teto de pares no proxy de fluxo
FLUXO_OI_MIN_PCT = 20.0              # |variacao de OI em 1h| p/ virar evento
FLUXO_TAKER_MIN = 0.60               # fracao taker (compra ou venda) p/ virar evento
FLUXO_PONTOS = 12                    # velas de 5m = 1h de OI/taker

# Catalogos do CMS da Binance que viram evento (os demais — 93
# atividades, 157 manutencao, 51 API, 128 airdrop — sao ruido para o
# trade e ficam fora de proposito; manutencao raramente move preco
# de forma previsivel).
CATALOGOS_ANUNCIO = {
    48: "listagem",     # New Cryptocurrency Listing
    49: "noticia",      # Latest Binance News (classifica por palavra-chave)
    161: "delistagem",  # Delisting
}

# Tipos acionaveis + direcao esperada. "outro" nunca vira evento.
# Tipos cuja direcao depende do sentimento do texto (parceria, upgrade,
# lancamento_ia, queima_token): positivo -> long, negativo -> short,
# neutro -> fora (sem direcao clara). Tipos de direcao fixa ignoram
# o sentimento do texto.
DIRECAO_TIPO = {
    "listagem": "long",
    "delistagem": "short",
    "seguranca": "short",
    "vazamento_dados": "short",
    "fluxo_baleia": None,  # decide pelo taker (compra -> long, venda -> short)
}
TIPOS_DIRECAO_SENTIMENTO = ("parceria", "upgrade", "lancamento_ia",
                            "queima_token")
TIPOS_ACIONAVEIS = tuple(DIRECAO_TIPO) + TIPOS_DIRECAO_SENTIMENTO

# Confianca por fonte (0-100). Anuncio oficial e fato confirmado;
# hack e fato confirmado mas o vinculo com a moeda pode ser por nome;
# fluxo e proxy (nao e fato); boato usa a probabilidade estimada.
CONFIANCA_ANUNCIO_OFICIAL = 90
CONFIANCA_HACK = 75
CONFIANCA_FLUXO = 60
CONFIANCA_NOTICIA_PALAVRA_CHAVE = 70

# Palavras que NAO sao moeda quando aparecem como nome de base no
# titulo de anuncio (palavra comum em ingles/portugues).
STOPLIST_NOME_BASE = {
    "the", "and", "for", "new", "will", "with", "from", "binance",
    "spot", "futures", "margin", "listing", "delist", "support",
    "notice", "update", "trading", "launch", "adds", "add",
}

# ---------------------------------------------------------------------------
# HTTP (JSON) — fail-open, nunca levanta
# ---------------------------------------------------------------------------

def http_get_json_padrao(url, params=None, timeout=(4, 7)):
    """GET publico que devolve JSON ja parseado (dict/list) ou None.
    `requests` se houver, senao `urllib` (stdlib). Nunca levanta."""
    try:
        if _requests is not None:
            resp = _requests.get(url, params=params or {}, timeout=timeout)
            if resp.status_code == 200:
                return resp.json()
            return None
        if _urlopen is None:
            return None
        alvo = url
        if params:
            alvo = url + ("&" if "?" in url else "?") + _urlencode(params)
        req = _UrlRequest(alvo, headers={
            "User-Agent": ("ZeusSentimentoUniverso/1.0 "
                           "(+https://github.com/Danilo0071/zeus_pwa)")})
        with _urlopen(req, timeout=timeout[1] if len(timeout) > 1 else 7) as r:
            if getattr(r, "status", 200) != 200:
                return None
            return json.loads(r.read().decode("utf-8", "replace"))
    except Exception:
        return None


def _para_ts(agora):
    if agora is None:
        return int(time.time())
    try:
        return int(agora)
    except Exception:
        return int(time.time())


def _normalizar_txt(texto):
    return re.sub(r"[^a-z0-9 ]+", " ", str(texto or "").lower()).strip()


# ---------------------------------------------------------------------------
# Universo: todos os pares USDT de futuros da Binance
# ---------------------------------------------------------------------------

def _cache_universo_valido(cache, agora_ts):
    """Cache valido = tem `atualizado_ts` e esta dentro do TTL (6h).
    Vale mesmo com universo vazio (exchangeInfo sem simbolos) — sem
    isso, um universo vazio nunca grudaria no cache e buscaria toda
    vez."""
    if not isinstance(cache, dict):
        return False
    try:
        ts = int(cache.get("atualizado_ts") or 0)
    except Exception:
        return False
    return ts > 0 and (agora_ts - ts) < UNIVERSO_CACHE_TTL_SEG


def construir_universo(http_get=None, cache=None, agora=None):
    """(universo, erro). `universo` = {"pares": set("XXXUSDT"),
    "base": {base: par}, "atualizado_ts": ts, "n": int}. `cache` e um
    dict que o chamador guarda entre varreduras (TTL 6h) — sem ele,
    busca toda vez. Erro -> (cache ou vazio, True); nunca levanta."""
    agora_ts = _para_ts(agora)
    if _cache_universo_valido(cache, agora_ts):
        return cache, False
    http = http_get or http_get_json_padrao
    try:
        dados = http("%s/fapi/v1/exchangeInfo" % BINANCE_FAPI)
    except Exception:
        dados = None
    if not isinstance(dados, dict) or not isinstance(dados.get("symbols"), list):
        # Erro no fetch: usa o cache mesmo que vencido (a lista de
        # pares muda pouco; melhor varrer com universo velho do que
        # nao varrer nada) — erro=True avisa o chamador.
        if isinstance(cache, dict) and cache.get("pares"):
            return cache, True
        return {"pares": set(), "base": {}, "atualizado_ts": 0, "n": 0}, True
    pares = set()
    base = {}
    for s in dados["symbols"]:
        try:
            if not isinstance(s, dict):
                continue
            if str(s.get("status") or "") != "TRADING":
                continue
            if str(s.get("contractType") or "") != "PERPETUAL":
                continue
            if str(s.get("quoteAsset") or "") != "USDT":
                continue
            simbolo = str(s.get("symbol") or "")
            base_asset = str(s.get("baseAsset") or "")
            if not simbolo.endswith("USDT") or not base_asset:
                continue
            # Sem token alavancado (nao existe em futuros, mas o
            # filtro custa nada e protege se a lista mudar).
            if base_asset.endswith(("UP", "DOWN", "BULL", "BEAR")) and len(base_asset) > 4:
                continue
            pares.add(simbolo)
            base[base_asset] = simbolo
        except Exception:
            continue
    universo = {"pares": pares, "base": base,
                "atualizado_ts": agora_ts, "n": len(pares)}
    if isinstance(cache, dict):
        cache.clear()
        cache.update(universo)
    return universo, False


# ---------------------------------------------------------------------------
# Fonte 1 — Anuncios da Binance (CMS do proprio site)
# ---------------------------------------------------------------------------

def buscar_anuncios_binance(http_get=None, catalogos=(48, 49, 161),
                            page_size=10):
    """(itens, erro). 1 chamada ao CMS da Binance; devolve os artigos
    dos catalogos pedidos: {titulo, codigo, publicado_ts, catalogo,
    catalogo_nome, url, fonte}. `url` e a pagina da categoria (o CMS
    nao devolve o link direto do artigo). Erro -> ([], True)."""
    http = http_get or http_get_json_padrao
    try:
        dados = http(BINANCE_CMS_URL, {"type": 1, "pageNo": 1,
                                        "pageSize": page_size})
    except Exception:
        dados = None
    if not isinstance(dados, dict):
        return [], True
    data = dados.get("data")
    if not isinstance(data, dict) or not isinstance(data.get("catalogs"), list):
        return [], True
    quer = set(catalogos or ())
    itens = []
    for cat in data["catalogs"]:
        try:
            if not isinstance(cat, dict):
                continue
            cid = int(cat.get("catalogId") or 0)
            if cid not in quer:
                continue
            nome = str(cat.get("catalogName") or "")
            for art in (cat.get("articles") or []):
                if not isinstance(art, dict):
                    continue
                titulo = str(art.get("title") or "").strip()
                if not titulo:
                    continue
                try:
                    ts = int(int(art.get("releaseDate") or 0) / 1000)
                except Exception:
                    ts = 0
                itens.append({
                    "titulo": titulo,
                    "codigo": str(art.get("code") or ""),
                    "publicado_ts": ts,
                    "catalogo": cid,
                    "catalogo_nome": nome,
                    "url": ("https://www.binance.com/en/support/"
                            "announcement/list/%d" % cid),
                    "fonte": "Binance Anuncios",
                })
        except Exception:
            continue
    return itens, False


def detectar_par_anuncio(titulo, universo):
    """Par do titulo de um anuncio, ou None. Ordem: (1) ticker entre
    parenteses — "(PREDICT)", "(GLMR)" — o formato padrao da Binance;
    (2) `XXXUSDT` no titulo; (3) nome da base (>= 4 letras, fora da
    stoplist) como palavra inteira no titulo. So vale par do universo
    (par listado em futuros USDT)."""
    pares = (universo or {}).get("pares") or set()
    base = (universo or {}).get("base") or {}
    texto = str(titulo or "")
    for tick in re.findall(r"\(([A-Za-z]{2,10})\)", texto):
        par = tick.upper() + "USDT"
        if par in pares:
            return par
    for simb in re.findall(r"\b([A-Za-z]{2,12})USDT\b", texto):
        par = simb.upper() + "USDT"
        if par in pares:
            return par
    norm = _normalizar_txt(texto)
    palavras = set(norm.split())
    for nome_base, par in base.items():
        nome = nome_base.lower()
        if len(nome) < 4 or nome in STOPLIST_NOME_BASE:
            continue
        if nome in palavras and par in pares:
            return par
    return None


# ---------------------------------------------------------------------------
# Fonte 2 — Hacks (DeFiLlama, gratis, sem chave)
# ---------------------------------------------------------------------------

def buscar_hacks_llama(http_get=None, janela_h=48, agora=None, cache=None):
    """(itens, erro). GET /hacks (historico todo; o chamador guarda
    em `cache` por 1h). Filtra por data (<= janela_h). Item:
    {nome, classificacao, tecnica, valor_usd, chains, data_ts,
    descricao, fonte}. Erro -> ([], True)."""
    agora_ts = _para_ts(agora)
    if isinstance(cache, dict) and cache.get("itens") is not None:
        try:
            if agora_ts - int(cache.get("ts") or 0) < HACKS_CACHE_TTL_SEG:
                brutos = cache["itens"]
                return _filtrar_hacks(brutos, janela_h, agora_ts), False
        except Exception:
            pass
    http = http_get or http_get_json_padrao
    try:
        dados = http(LLAMA_HACKS_URL)
    except Exception:
        dados = None
    if not isinstance(dados, list):
        return [], True
    if isinstance(cache, dict):
        cache.clear()
        cache.update({"itens": dados, "ts": agora_ts})
    return _filtrar_hacks(dados, janela_h, agora_ts), False


def _filtrar_hacks(brutos, janela_h, agora_ts):
    corte = agora_ts - int(janela_h) * 3600
    itens = []
    for h in (brutos or []):
        try:
            if not isinstance(h, dict):
                continue
            ts = int(h.get("date") or 0)
            if ts <= 0 or ts < corte:
                continue
            itens.append({
                "nome": str(h.get("name") or "").strip(),
                "classificacao": str(h.get("classification") or ""),
                "tecnica": str(h.get("technique") or ""),
                "valor_usd": h.get("amount"),
                "chains": list(h.get("chain") or []),
                "data_ts": ts,
                "descricao": str(h.get("description") or "")[:500],
                "fonte": "DeFiLlama",
            })
        except Exception:
            continue
    return itens


def detectar_par_hack(item, universo):
    """Par de um hack, ou None. O nome do projeto raramente e o
    ticker: tenta (1) ticker entre parenteses ou XXXUSDT no nome/
    descricao; (2) nome do projeto como palavra inteira no texto
    (base do universo, >= 4 letras). Sem par, o hack nao vira
    evento por moeda (vira, no maximo, contexto de mercado — fora
    deste modulo)."""
    pares = (universo or {}).get("pares") or set()
    base = (universo or {}).get("base") or {}
    texto = "%s %s" % (item.get("nome") or "", item.get("descricao") or "")
    for tick in re.findall(r"\(([A-Za-z]{2,10})\)", texto):
        par = tick.upper() + "USDT"
        if par in pares:
            return par
    for simb in re.findall(r"\b([A-Za-z]{2,12})USDT\b", texto):
        par = simb.upper() + "USDT"
        if par in pares:
            return par
    norm = _normalizar_txt(texto)
    palavras = set(norm.split())
    for nome_base, par in base.items():
        nome = nome_base.lower()
        if len(nome) < 4 or nome in STOPLIST_NOME_BASE:
            continue
        if nome in palavras and par in pares:
            return par
    return None


# ---------------------------------------------------------------------------
# Fonte 3 — Fluxo/baleia (proxy: OI + taker, endpoints publicos fapi)
# ---------------------------------------------------------------------------

def buscar_fluxo_par(http_get=None, par=None, pontos=FLUXO_PONTOS):
    """Proxy de fluxo para UM par, ou None. Busca OI (5m, 1h) e taker
    compra/venda (5m, 1h); devolve {par, oi_var_pct, taker_buy_ratio,
    oi_atual}. Qualquer falha -> None (o par e pulado, nunca inventa
    numero)."""
    if not par:
        return None
    http = http_get or http_get_json_padrao
    try:
        oi = http("%s/fapi/v1/openInterestHist" % BINANCE_FAPI,
                  {"symbol": par, "period": "5m", "limit": pontos})
        taker = http("%s/fapi/v1/takerBuySellVol" % BINANCE_FAPI,
                     {"symbol": par, "period": "5m", "limit": pontos})
    except Exception:
        return None
    try:
        if not isinstance(oi, list) or len(oi) < 2:
            return None
        if not isinstance(taker, list) or len(taker) < 2:
            return None
        oi_vals = [float(o.get("sumOpenInterest") or 0.0) for o in oi
                   if isinstance(o, dict)]
        if len(oi_vals) < 2 or oi_vals[0] <= 0:
            return None
        oi_var = (oi_vals[-1] / oi_vals[0] - 1.0) * 100.0
        buy = sum(float(t.get("buyVol") or 0.0) for t in taker
                  if isinstance(t, dict))
        sell = sum(float(t.get("sellVol") or 0.0) for t in taker
                   if isinstance(t, dict))
        if buy + sell <= 0:
            return None
        return {"par": par, "oi_var_pct": round(oi_var, 2),
                "taker_buy_ratio": round(buy / (buy + sell), 4),
                "oi_atual": oi_vals[-1]}
    except Exception:
        return None


def evento_fluxo(fluxo):
    """Evento a partir do proxy de fluxo, ou None quando nao passa do
    limiar. OI sobe >= 20% em 1h + taker >= 60% para um lado =
    baleia/fluxo entrando naquele lado. OI caindo e desmonte (nao
    vira evento — nao da para saber o lado de quem sai)."""
    if not isinstance(fluxo, dict):
        return None
    try:
        oi_var = float(fluxo.get("oi_var_pct") or 0.0)
        ratio = float(fluxo.get("taker_buy_ratio") or 0.0)
    except Exception:
        return None
    if abs(oi_var) < FLUXO_OI_MIN_PCT:
        return None
    if oi_var > 0 and ratio >= FLUXO_TAKER_MIN:
        direcao = "long"
    elif oi_var > 0 and (1.0 - ratio) >= FLUXO_TAKER_MIN:
        direcao = "short"
    else:
        return None
    return {
        "par": fluxo.get("par"),
        "tipo_evento": "fluxo_baleia",
        "direcao_esperada": direcao,
        "fonte": "Binance OI/taker",
        "ts": int(time.time()),
        "confianca": CONFIANCA_FLUXO,
        "titulo": ("Fluxo: OI %+0.1f%% em 1h, taker %s %0.0f%% (%s)"
                   % (oi_var, "compra" if direcao == "long" else "venda",
                      (ratio if direcao == "long" else 1.0 - ratio) * 100.0,
                      fluxo.get("par") or "")),
        "url": "",
    }


# ---------------------------------------------------------------------------
# Classificacao por palavra-chave (anuncios do catalogo 49 / noticias)
# ---------------------------------------------------------------------------

PALAVRAS_TIPO_UNIVERSO = (
    ("queima_token", ("queima", "burn", "burned", "token burn",
                      "queimado", "queimados")),
    ("vazamento_dados", ("vazamento de dados", "data breach", "data leak",
                         "dados vazados", "leaked data", "leilao de dados",
                         "credit cards", "cartoes de credito",
                         "dados de clientes", "dark web", "darkweb")),
    ("seguranca", ("hack", "hacked", "breach", "exploit", "ataque",
                   "attack", "roubo", "stolen", "invadido", "invadir",
                   "ransomware", "phishing", "vulnerabilidade",
                   "vulnerability", "seguranca cibernetica",
                   "cybersecurity", "vazamento")),
    ("lancamento_ia", ("inteligencia artificial", "artificial intelligence",
                       "lancamento de ia", "modelo de ia", "agente de ia",
                       "meta ai", "openai", "chatgpt", "ia generativa",
                       "generative ai")),
    # "delistagem" ANTES de "listagem" de proposito: "delisted" contem
    # "listed" e "delistagem" contem "listagem" — se listagem viesse
    # primeiro, toda delistagem seria classificada como listagem.
    ("delistagem", ("delistagem", "delist", "delisted", "delisting",
                    "remocao", "removal", "will delist")),
    ("listagem", ("listagem", "listing", "listed", "listada", "listado",
                  "will list", "adds")),
    ("parceria", ("parceria", "partnership", "partner")),
    ("upgrade", ("upgrade", "hard fork", "fork", "atualizacao", "mainnet")),
    ("fluxo_baleia", ("baleia", "whale", "whales",
                      "compra demais", "venda demais",
                      "open interest dispara", "oi dispara")),
)


def classificar_tipo_universo(titulo, resumo=""):
    """(tipo_evento,). Palavras-chave por prioridade; "outro" quando
    nada casa (e "outro" nunca vira evento)."""
    norm = _normalizar_txt("%s %s" % (titulo or "", resumo or ""))
    for tipo, palavras in PALAVRAS_TIPO_UNIVERSO:
        for p in palavras:
            if p in norm:
                return tipo
    return "outro"


def _sentimento_texto(titulo, resumo=""):
    """Sentimento simples do texto (positivo/negativo/neutro) — so
    para decidir a direcao dos tipos que dependem dele. Regras
    explicaveis, sem LLM."""
    norm = _normalizar_txt("%s %s" % (titulo or "", resumo or ""))
    # Palavras SEM acento: _normalizar_txt troca acento por espaco
    # ("lançamento" vira "lan amento" e nunca casaria).
    pos = ("lancamento", "parceria", "listagem", "queima",
           "burn", "upgrade", "lanca", "anuncia", "expansao",
           "novo", "suporte", "adiciona", "integracao")
    neg = ("delist", "delistagem", "remocao", "hack", "ataque",
           "roubo", "vazamento", "suspende", "suspensao",
           "adiado", "adiamento", "atraso", "falha", "vulnerabilidade",
           "exploit", "breach")
    n_pos = sum(1 for p in pos if p in norm)
    n_neg = sum(1 for n in neg if n in norm)
    if n_pos > n_neg:
        return "positivo"
    if n_neg > n_pos:
        return "negativo"
    return "neutro"


# ---------------------------------------------------------------------------
# Filtro de relevancia + montagem dos eventos
# ---------------------------------------------------------------------------

def _chave_evento(item):
    """Chave ESTAVEL p/ dedup entre varreduras: "PAR|4 palavras"
    (o mesmo desenho de `_chave_boato_str` do sentimento — o id do
    registro muda a cada rodada, a chave nao). Sem par ou sem
    palavras, devolve "" (nao dedupavel — nao entra no conjunto)."""
    par = item.get("par") or ""
    norm = _normalizar_txt(item.get("titulo") or "")
    palavras = [p for p in norm.split()
                if p not in ("o", "a", "os", "as", "de", "do", "da", "em",
                             "para", "que", "um", "uma", "e", "rumor",
                             "boato", "binance", "will")]
    if not par or not palavras:
        return ""
    return "%s|%s" % (par, " ".join(palavras[:4]))


def montar_eventos(itens, universo, agora=None, ja_vistos=None,
                   max_eventos=EVENTOS_MAX):
    """Filtro de relevancia + montagem. `itens` sao dicts com titulo,
    resumo, fonte, publicado_ts, tipo_evento (ou None p/ classificar),
    confianca (ou None), sentimento (ou None) e `par` (ou None p/
    detectar). So vira evento o item que (a) nomeia moeda especifica
    do universo, (b) tem tipo acionavel, (c) e fresco (janela por
    fonte: anuncio 6h, hack 48h, fluxo 1h — `janela_seg` no item
    sobrepoe) e (d) passa dedup por chave estavel. `ja_vistos` e um
    set que o chamador guarda (o bot persiste no estado local).
    Devolve (eventos, rejeitados_n). Ordenado por confianca desc;
    teto `max_eventos`. Nunca levanta."""
    agora_ts = _para_ts(agora)
    vistos = ja_vistos if isinstance(ja_vistos, set) else set()
    eventos = []
    rejeitados = 0
    for item in (itens or []):
        try:
            if not isinstance(item, dict):
                rejeitados += 1
                continue
            titulo = str(item.get("titulo") or "").strip()
            if not titulo:
                rejeitados += 1
                continue
            par = item.get("par") or detectar_par_anuncio(titulo, universo)
            if not par or par not in ((universo or {}).get("pares") or set()):
                rejeitados += 1
                continue
            tipo = item.get("tipo_evento") or classificar_tipo_universo(
                titulo, item.get("resumo") or "")
            if tipo not in TIPOS_ACIONAVEIS:
                rejeitados += 1
                continue
            fonte = str(item.get("fonte") or "")
            janela = item.get("janela_seg")
            if janela is None:
                if fonte == "DeFiLlama":
                    janela = JANELA_HACK_SEG
                elif fonte == "Binance OI/taker":
                    janela = JANELA_FLUXO_SEG
                else:
                    janela = JANELA_ANUNCIO_SEG
            ts = int(item.get("publicado_ts") or item.get("ts") or 0)
            if ts <= 0 or agora_ts - ts > int(janela):
                rejeitados += 1
                continue
            chave = _chave_evento({"par": par, "titulo": titulo})
            if chave and chave in vistos:
                rejeitados += 1
                continue
            if chave:
                vistos.add(chave)
            # Direcao: fixa por tipo, ou pelo sentimento do texto.
            if tipo in DIRECAO_TIPO and DIRECAO_TIPO[tipo] is not None:
                direcao = DIRECAO_TIPO[tipo]
            elif tipo == "fluxo_baleia":
                direcao = item.get("direcao_esperada")
                if direcao not in ("long", "short"):
                    rejeitados += 1
                    continue
            else:
                sentimento = item.get("sentimento") or _sentimento_texto(
                    titulo, item.get("resumo") or "")
                if sentimento == "positivo":
                    direcao = "long"
                elif sentimento == "negativo":
                    direcao = "short"
                else:
                    rejeitados += 1
                    continue
            confianca = item.get("confianca")
            if confianca is None:
                if fonte == "Binance Anuncios":
                    confianca = CONFIANCA_ANUNCIO_OFICIAL
                elif fonte == "DeFiLlama":
                    confianca = CONFIANCA_HACK
                elif fonte == "Binance OI/taker":
                    confianca = CONFIANCA_FLUXO
                else:
                    confianca = CONFIANCA_NOTICIA_PALAVRA_CHAVE
            try:
                confianca = max(1, min(100, int(confianca)))
            except Exception:
                confianca = CONFIANCA_NOTICIA_PALAVRA_CHAVE
            eventos.append({
                "par": par,
                "tipo_evento": tipo,
                "direcao_esperada": direcao,
                "fonte": fonte,
                "ts": ts,
                "confianca": confianca,
                "titulo": titulo[:200],
                "url": str(item.get("url") or ""),
            })
        except Exception:
            rejeitados += 1
            continue
    eventos.sort(key=lambda e: (-e["confianca"], e["par"]))
    return eventos[:max_eventos], rejeitados


# ---------------------------------------------------------------------------
# Coleta completa (1 varredura) + loja de eventos vivos
# ---------------------------------------------------------------------------

def coletar_eventos(http_get=None, universo=None, pares_fluxo=None,
                    agora=None, ja_vistos=None, cache=None):
    """Uma rodada de coleta de eventos por moeda. Devolve (eventos,
    resumo_fontes). `resumo_fontes` = {fontes_ok, fontes_falha,
    universo_n, rejeitados_n}. `cache` e um dict do chamador para os
    caches de universo (6h) e hacks (1h). Nunca levanta."""
    agora_ts = _para_ts(agora)
    http = http_get or http_get_json_padrao
    fontes_ok = []
    fontes_falha = []
    cache = cache if isinstance(cache, dict) else {}
    universo, erro_uni = construir_universo(
        http, cache.setdefault("universo", {}), agora_ts)
    if erro_uni and not universo.get("pares"):
        return [], {"fontes_ok": fontes_ok,
                    "fontes_falha": ["universo: exchangeInfo fora do ar"],
                    "universo_n": 0, "rejeitados_n": 0}
    itens = []
    anuncios, erro_an = buscar_anuncios_binance(http)
    if erro_an:
        fontes_falha.append("Binance Anuncios: fora do ar")
    else:
        fontes_ok.append("Binance Anuncios")
        for art in anuncios:
            tipo = CATALOGOS_ANUNCIO.get(art.get("catalogo"))
            if tipo == "noticia":
                tipo = None  # classifica por palavra-chave
            itens.append({
                "titulo": art.get("titulo") or "",
                "resumo": "",
                "fonte": "Binance Anuncios",
                "publicado_ts": art.get("publicado_ts") or 0,
                "tipo_evento": tipo,
                "url": art.get("url") or "",
                "janela_seg": JANELA_ANUNCIO_SEG,
            })
    hacks, erro_hk = buscar_hacks_llama(
        http, agora=agora_ts, cache=cache.setdefault("hacks", {}))
    if erro_hk:
        fontes_falha.append("DeFiLlama: fora do ar")
    else:
        fontes_ok.append("DeFiLlama")
        for hack in hacks:
            par = detectar_par_hack(hack, universo)
            if not par:
                continue
            itens.append({
                "titulo": ("Hack: %s (%s, US$ %s)"
                           % (hack.get("nome") or "?",
                              hack.get("classificacao") or "?",
                              hack.get("valor_usd") or "?")),
                "resumo": hack.get("descricao") or "",
                "fonte": "DeFiLlama",
                "publicado_ts": hack.get("data_ts") or 0,
                "tipo_evento": "seguranca",
                "par": par,
                "confianca": CONFIANCA_HACK,
                "url": "",
                "janela_seg": JANELA_HACK_SEG,
            })
    for par in list(pares_fluxo or [])[:FLUXO_WATCH_MAX]:
        fluxo = buscar_fluxo_par(http, par)
        if fluxo is None:
            continue
        ev = evento_fluxo(fluxo)
        if ev is None:
            continue
        fontes_ok.append("Binance OI/taker:%s" % par)
        itens.append({
            "titulo": ev["titulo"],
            "resumo": "",
            "fonte": "Binance OI/taker",
            "publicado_ts": ev["ts"],
            "tipo_evento": "fluxo_baleia",
            "direcao_esperada": ev["direcao_esperada"],
            "par": par,
            "confianca": CONFIANCA_FLUXO,
            "url": "",
            "janela_seg": JANELA_FLUXO_SEG,
        })
    eventos, rejeitados = montar_eventos(itens, universo, agora_ts, ja_vistos)
    return eventos, {"fontes_ok": fontes_ok, "fontes_falha": fontes_falha,
                     "universo_n": universo.get("n") or 0,
                     "rejeitados_n": rejeitados}


# Loja de eventos vivos (memoria do processo): a varredura viva do
# sentimento escreve aqui; a varredura do vigia le daqui e anexa ao
# job vigia_sugestao. Evento e transitorio (ordem do Danilo 09/24):
# so vale fresco (teto 20 min por padrao).
_ULTIMOS_EVENTOS = {"ts": 0, "eventos": []}


def registrar_eventos_vivos(eventos, agora=None):
    """Guarda os eventos da ultima varredura viva (troca atomica da
    referencia — seguro entre as threads do bot)."""
    try:
        _ULTIMOS_EVENTOS["ts"] = _para_ts(agora)
        _ULTIMOS_EVENTOS["eventos"] = list(eventos or [])
    except Exception:
        pass


def ultimos_eventos_vivos(max_idade_s=1200, agora=None):
    """Eventos frescos da ultima varredura viva, ou [] quando nao ha
    varredura recente. Nunca levanta."""
    try:
        agora_ts = _para_ts(agora)
        if agora_ts - int(_ULTIMOS_EVENTOS.get("ts") or 0) > int(max_idade_s):
            return []
        return list(_ULTIMOS_EVENTOS.get("eventos") or [])
    except Exception:
        return []


# ---------------------------------------------------------------------------
# Lote fora do leque (para o job sentimento_lote)
# ---------------------------------------------------------------------------

def lote_fora_do_leque(registros, pares_leque=None, agora=None,
                       max_itens=10):
    """Itens fora do leque com probabilidade, para o grupo girar a
    segunda vaga. `registros` sao os itens da varredura viva (cada um
    com par, tipo, probabilidade, tipo_evento, sentimento, fonte,
    ts). Boato: probabilidade estimada; noticia confirmada: 100
    (fato). Ordenado por probabilidade desc; teto 10. Nunca levanta."""
    agora_ts = _para_ts(agora)
    leque = set(pares_leque or [])
    lote = []
    for item in (registros or []):
        try:
            if not isinstance(item, dict):
                continue
            par = item.get("par")
            if not par or par in leque:
                continue
            if item.get("tipo") == "boato":
                prob = int(item.get("probabilidade") or 0)
            elif item.get("tipo") == "noticia":
                prob = 100
            else:
                continue
            ts = int(item.get("publicado_ts") or item.get("registrado_ts") or 0)
            if ts > 0 and agora_ts - ts > 24 * 3600:
                continue
            lote.append({
                "par": par,
                "probabilidade": prob,
                "tipo_evento": item.get("tipo_evento") or "outro",
                "sentimento": item.get("sentimento") or "neutro",
                "fonte": item.get("fonte") or "",
                "ts": ts,
                "titulo": str(item.get("titulo") or "")[:160],
            })
        except Exception:
            continue
    lote.sort(key=lambda i: (-i["probabilidade"], i["par"]))
    return lote[:max_itens]


# ---------------------------------------------------------------------------
# Autoteste (python3 zeus_sentimento_universo.py)
# ---------------------------------------------------------------------------

def _autoteste():
    """Roda os testes mockados. Devolve 0 se tudo passar."""
    import unittest

    class _TesteUniverso(unittest.TestCase):
        def test_exchangeinfo_filtra(self):
            def http(url, params=None):
                return {"symbols": [
                    {"symbol": "BTCUSDT", "status": "TRADING",
                     "contractType": "PERPETUAL", "quoteAsset": "USDT",
                     "baseAsset": "BTC"},
                    {"symbol": "PREDICTUSDT", "status": "TRADING",
                     "contractType": "PERPETUAL", "quoteAsset": "USDT",
                     "baseAsset": "PREDICT"},
                    {"symbol": "ETHUSD", "status": "TRADING",
                     "contractType": "PERPETUAL", "quoteAsset": "USD",
                     "baseAsset": "ETH"},
                    {"symbol": "OLDUSDT", "status": "BREAK",
                     "contractType": "PERPETUAL", "quoteAsset": "USDT",
                     "baseAsset": "OLD"},
                    {"symbol": "BTCUSDT_250926", "status": "TRADING",
                     "contractType": "CURRENT_QUARTER", "quoteAsset": "USDT",
                     "baseAsset": "BTC"},
                ]}
            uni, erro = construir_universo(http, {}, agora=1000000)
            self.assertFalse(erro)
            self.assertEqual(uni["pares"], {"BTCUSDT", "PREDICTUSDT"})
            self.assertEqual(uni["base"]["PREDICT"], "PREDICTUSDT")

        def test_cache_vale_6h(self):
            chamadas = []
            def http(url, params=None):
                chamadas.append(url)
                return {"symbols": []}
            cache = {}
            construir_universo(http, cache, agora=1000000)
            construir_universo(http, cache, agora=1000000 + 3600)
            self.assertEqual(len(chamadas), 1)

    class _TesteFontes(unittest.TestCase):
        def test_anuncios_catalogos(self):
            def http(url, params=None):
                return {"code": "000000", "data": {"catalogs": [
                    {"catalogId": 48, "catalogName": "New Cryptocurrency Listing",
                     "articles": [{"title": "Binance Will List Foo (FOO)",
                                   "code": "abc", "releaseDate": 1796982305000}]},
                    {"catalogId": 161, "catalogName": "Delisting",
                     "articles": [{"title": "Binance Will Delist Bar (BAR)",
                                   "code": "def", "releaseDate": 1796982305000}]},
                    {"catalogId": 93, "catalogName": "Latest Activities",
                     "articles": [{"title": "Sorteio",
                                   "code": "ghi", "releaseDate": 1796982305000}]},
                ]}}
            itens, erro = buscar_anuncios_binance(http)
            self.assertFalse(erro)
            self.assertEqual(len(itens), 2)
            self.assertEqual(itens[0]["catalogo"], 48)

        def test_hacks_filtra_janela(self):
            def http(url, params=None):
                return [
                    {"date": 1796980000, "name": "Foo Protocol",
                     "classification": "Access Control", "technique": "x",
                     "amount": 1000000, "chain": ["Ethereum"],
                     "description": "Foo hack"},
                    {"date": 1700000000, "name": "Old",
                     "classification": "Access Control", "technique": "x",
                     "amount": 1, "chain": ["Bitcoin"], "description": "old"},
                ]
            itens, erro = buscar_hacks_llama(http, agora=1796988600)
            self.assertFalse(erro)
            self.assertEqual(len(itens), 1)
            self.assertEqual(itens[0]["nome"], "Foo Protocol")

        def test_fluxo_limiar(self):
            oi = [{"sumOpenInterest": "100"}, {"sumOpenInterest": "125"}]
            taker = [{"buyVol": "80", "sellVol": "20"},
                     {"buyVol": "80", "sellVol": "20"}]
            def http(url, params=None):
                if "openInterestHist" in url:
                    return oi
                return taker
            fluxo = buscar_fluxo_par(http, "FOOUSDT", pontos=2)
            self.assertIsNotNone(fluxo)
            self.assertAlmostEqual(fluxo["oi_var_pct"], 25.0)
            ev = evento_fluxo(fluxo)
            self.assertEqual(ev["direcao_esperada"], "long")
            self.assertEqual(ev["tipo_evento"], "fluxo_baleia")

    class _TesteEventos(unittest.TestCase):
        def setUp(self):
            self.uni = {"pares": {"FOOUSDT", "BARUSDT", "BTCUSDT"},
                        "base": {"FOO": "FOOUSDT", "BAR": "BARUSDT",
                                 "BTC": "BTCUSDT"},
                        "atualizado_ts": 1796988600, "n": 3}
            self.agora = 1796988600

        def test_listagem_vira_evento_long(self):
            evs, rej = montar_eventos([{
                "titulo": "Binance Will List Foo (FOO)",
                "fonte": "Binance Anuncios",
                "publicado_ts": self.agora - 3600,
                "tipo_evento": "listagem",
                "url": "u"}], self.uni, self.agora, set())
            self.assertEqual(len(evs), 1)
            self.assertEqual(evs[0]["par"], "FOOUSDT")
            self.assertEqual(evs[0]["direcao_esperada"], "long")
            self.assertEqual(evs[0]["confianca"], 90)

        def test_filtro_rejeita_ruido(self):
            vistos = set()
            itens = [
                # sem moeda do universo
                {"titulo": "Binance Will List Zzz (ZZZ)",
                 "fonte": "Binance Anuncios",
                 "publicado_ts": self.agora - 60, "tipo_evento": "listagem"},
                # tipo outro
                {"titulo": "Foo faz aniversario",
                 "fonte": "Binance Anuncios",
                 "publicado_ts": self.agora - 60, "tipo_evento": "outro",
                 "par": "FOOUSDT"},
                # velho (> 6h)
                {"titulo": "Binance Will List Bar (BAR)",
                 "fonte": "Binance Anuncios",
                 "publicado_ts": self.agora - 7 * 3600,
                 "tipo_evento": "listagem"},
                # duplicado
                {"titulo": "Binance Will List Foo (FOO)",
                 "fonte": "Binance Anuncios",
                 "publicado_ts": self.agora - 60, "tipo_evento": "listagem"},
                {"titulo": "Binance Will List Foo (FOO)",
                 "fonte": "Binance Anuncios",
                 "publicado_ts": self.agora - 30, "tipo_evento": "listagem"},
            ]
            evs, rej = montar_eventos(itens, self.uni, self.agora, vistos)
            self.assertEqual(len(evs), 1)
            self.assertEqual(evs[0]["par"], "FOOUSDT")
            self.assertEqual(rej, 4)

        def test_lote_fora_do_leque(self):
            regs = [
                {"par": "FOOUSDT", "tipo": "boato", "probabilidade": 72,
                 "tipo_evento": "listagem", "sentimento": "positivo",
                 "fonte": "X", "publicado_ts": self.agora - 100,
                 "titulo": "Foo pode listar"},
                {"par": "BTCUSDT", "tipo": "boato", "probabilidade": 90,
                 "tipo_evento": "parceria", "sentimento": "positivo",
                 "fonte": "X", "publicado_ts": self.agora - 100,
                 "titulo": "BTC parceria"},
                {"par": "BARUSDT", "tipo": "noticia", "probabilidade": 0,
                 "tipo_evento": "seguranca", "sentimento": "negativo",
                 "fonte": "Y", "publicado_ts": self.agora - 100,
                 "titulo": "Bar hack"},
            ]
            lote = lote_fora_do_leque(regs, ["BTCUSDT"], self.agora)
            self.assertEqual([i["par"] for i in lote],
                             ["BARUSDT", "FOOUSDT"])
            self.assertEqual(lote[0]["probabilidade"], 100)
            self.assertEqual(lote[1]["probabilidade"], 72)

    suite = unittest.TestLoader().loadTestsFromTestCase(_TesteUniverso)
    suite.addTests(unittest.TestLoader().loadTestsFromTestCase(_TesteFontes))
    suite.addTests(unittest.TestLoader().loadTestsFromTestCase(_TesteEventos))
    res = unittest.TextTestRunner(verbosity=2).run(suite)
    return 0 if res.wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(_autoteste())

"""Reserva do Tavily (aprovado 13/12/2026): cota de dezembro em 80%.

Tavily fica reservado para (a) catalisador de trade e (b) busca do
criador. O resto cai para a busca alternativa que ja existe no Zeus
(DuckDuckGo HTML em buscar_web). Consultas repetidas sao cacheadas
em memoria do processo (TTL 6 h, teto 200 entradas) — sem escrita
nova em B2/R2, sem custo. Modulo stdlib puro e testavel; quem chama
(bot) injeta nada, so consulta a decisao e o cache.
"""

import re
import time
import unicodedata

CACHE_TTL_SEG = 6 * 3600
CACHE_MAX = 200
USOS_RESERVADOS = ("trade", "criador")

# Sinais de catalisador de trade numa consulta livre.
_SINAIS_TRADE = (
    "unlock", "listing", "listagem", "delist", "binance futures",
    "funding rate", "open interest", "catalisador", "token unlock",
    "mainnet", "airdrop snapshot", "etf approval", "sec approval",
)

_cache = {}
_stats = {"tavily": 0, "alternativa": 0, "cache": 0}

__all__ = ["classificar_uso", "pode_usar_tavily", "cache_get",
           "cache_put", "registrar", "stats", "limpar_cache"]


def _norm(texto):
    t = unicodedata.normalize("NFD", str(texto or "").lower())
    t = "".join(c for c in t if unicodedata.category(c) != "Mn")
    return re.sub(r"\s+", " ", t).strip()


def classificar_uso(consulta, uso=None):
    """'trade' | 'criador' | 'geral'. Uso explicito manda; sem uso,
    so sinais claros de catalisador viram 'trade' — o resto e 'geral'
    (busca alternativa), que e o ponto da reserva."""
    if uso in USOS_RESERVADOS or uso == "geral":
        return uso
    n = _norm(consulta)
    if any(s in n for s in _SINAIS_TRADE):
        return "trade"
    return "geral"


def pode_usar_tavily(consulta, uso=None):
    return classificar_uso(consulta, uso) in USOS_RESERVADOS


def cache_get(consulta, agora=None):
    """Valor cacheado (texto ou lista) ou None. Expirado = None."""
    chave = _norm(consulta)
    item = _cache.get(chave)
    if item is None:
        return None
    ts, valor = item
    if (agora or time.time()) - ts > CACHE_TTL_SEG:
        _cache.pop(chave, None)
        return None
    _stats["cache"] += 1
    return valor


def cache_put(consulta, valor, agora=None):
    if valor in (None, "", []):
        return
    if len(_cache) >= CACHE_MAX:
        _cache.pop(next(iter(_cache)), None)  # sai a mais antiga
    _cache[_norm(consulta)] = (agora or time.time(), valor)


def registrar(fonte):
    if fonte in _stats:
        _stats[fonte] += 1


def stats():
    return dict(_stats)


def limpar_cache():
    _cache.clear()
    for k in _stats:
        _stats[k] = 0

"""Vigia silencio 15/12: dedup 30min por chave fixa calava rodada nova;
escaneados 465 != 562 (set demo 554, intersecao com ticker fapi).
Mock puro, sem rede/segredo. Roda: python3 tests/test_vigia_silencio.py
(a partir da raiz do repo, com agentes/zeus_vigia.py ao lado)."""
import importlib.util
import os
import sys

_RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _cand in (os.path.join(_RAIZ, "agentes", "zeus_vigia.py"),
              os.path.join(os.getcwd(), "agentes", "zeus_vigia.py")):
    if os.path.exists(_cand):
        _spec = importlib.util.spec_from_file_location("zeus_vigia", _cand)
        V = importlib.util.module_from_spec(_spec)
        _spec.loader.exec_module(V)
        break
else:
    raise SystemExit("zeus_vigia.py nao encontrado")

FALHAS = []


def check(nome, cond):
    print(("PASS " if cond else "FAIL ") + nome)
    if not cond:
        FALHAS.append(nome)


def http_mock(url, params=None):
    if url.endswith("/ticker/24hr"):
        return [
            {"symbol": "EULUSDT", "quoteVolume": "9000000",
             "priceChangePercent": "4.2", "lastPrice": "0.7179"},
            {"symbol": "XMRUSDT", "quoteVolume": "20000000",
             "priceChangePercent": "1.1", "lastPrice": "351.04"},
            {"symbol": "ENAUSDT", "quoteVolume": "30000000",
             "priceChangePercent": "-2.0", "lastPrice": "0.0992"},
            {"symbol": "NAODEMOUSDT", "quoteVolume": "99999999",
             "priceChangePercent": "9.9", "lastPrice": "1.0"},
        ]
    if url.endswith("/premiumIndex"):
        return [{"symbol": "EULUSDT", "lastFundingRate": -0.002557}]
    return None


def analise_mock(http_get, par, agora=None):
    base = {"score_tecnico": 0, "componentes": {}, "preco": 1.0,
            "vol_ratio": 0.5, "rsi_15m": 50.0, "ema200_dist_pct": 0.0,
            "funding_pct": 0.0, "atr_15m_pct": 1.0,
            "dist_resistencia_pct": 4.5, "dist_suporte_pct": 4.5}
    if par == "EULUSDT":  # candidato forte real de 15/12 18:16
        base.update(score_tecnico=4, preco=0.7179, vol_ratio=1.64,
                    rsi_15m=67.0, funding_pct=-0.2557)
    return base


V.analisar_par = analise_mock
planos_velhos = [{"par": "EULUSDT", "lado": "BUY", "zona_min": 0.698,
                  "zona_max": 0.705, "motivo": "reteste velho"}]
resumo = V.varredura_leque_20min(
    http_mock, ["XMRUSDT", "ENAUSDT"], "grupo",
    agora=1797370000, memoria={}, planos=planos_velhos)

check("universo_demo_n == len(DEMO_TRADING_USDT)",
      resumo["universo_demo_n"] == len(V.DEMO_TRADING_USDT))
check("escaneados = demo com ticker (3, fora da demo fora)",
      resumo["escaneados_n"] == 3)
check("sem_ticker_n honesto", resumo["sem_ticker_n"]
      == len(V.DEMO_TRADING_USDT) - 3)
cands = [c for c in resumo["candidatos"] if c["par"] == "EULUSDT"]
check("candidato forte NAO barrado por plano velho fora da zona",
      len(cands) == 1 and cands[0].get("plano_sugerido"))
if cands:
    ps = cands[0]["plano_sugerido"]
    check("plano_sugerido na zona do preco atual",
          ps["zona_min"] <= 0.7179 <= ps["zona_max"])
    check("gates intactos vol>=0,85 RRliq>=1,8",
          cands[0]["vol_ratio"] >= 0.85 and cands[0]["rr_liq"] >= 1.8)

# Chave com bucket: mesma decisao, rodada nova (bucket+1) = chave nova,
# dedup de 30min nao cala; mesma rodada = mesma chave (dedup vale).
def chave(par, lado, ts):
    return "vigia_sugestao:%s:%s:%d" % (par, lado, int(ts) // 300)


check("bucket muda a chave na rodada seguinte",
      chave("EULUSDT", "BUY", 1797370000)
      != chave("EULUSDT", "BUY", 1797370000 + 300))
check("mesma rodada mesma chave",
      chave("EULUSDT", "BUY", 1797370000)
      == chave("EULUSDT", "BUY", 1797370000 + 60))

# Bot: chaves do vigia carregam bucket e log de nao-postado existe.
_bot = os.path.join(_RAIZ, "bot_telegram_loop.py")
if os.path.exists(_bot):
    src = open(_bot).read()
    check("bot chave candidato com bucket",
          'chave = "vigia_sugestao:%s:%s:%d"' in src)
    check("bot chave mira com bucket",
          'chave = "vigia_sugestao:mira:%s:%s:%d"' in src)
    check("bot loga job NAO postado", "job NAO postado" in src)
    check("bot dados universo_demo_n", '"universo_demo_n"' in src)

def test_vigia_silencio():
    assert not FALHAS, FALHAS

print("RESULTADO:", "PASS" if not FALHAS else "FAIL %s" % FALHAS)
if __name__ == "__main__":
    sys.exit(1 if FALHAS else 0)

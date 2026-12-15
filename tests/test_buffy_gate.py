"""Buffy parte2: gate nao-esticar + vigia 12 pares sem pump (mock puro)."""
import ast, importlib.util, pathlib, unittest

RAIZ = pathlib.Path(__file__).resolve().parents[1]

def _vetos():
    arv = ast.parse((RAIZ / "bot_telegram_loop.py").read_text(encoding="utf-8"))
    nos = [n for n in arv.body if isinstance(n, ast.FunctionDef) and n.name == "_vetos_sinal"]
    esc = {"MIN_ATR_PCT": 0.1, "FATOR_TAXA_MIN": 1.0, "_custo_total_taxas_pct": lambda: 0.1,
           "EXIGIR_TENDENCIA_ALINHADA": False, "EXIGIR_EMA200_1H": False,
           "EMA200_CRUZAMENTOS_MAX": 99, "SCORE_FORTE": 3, "VOL_RATIO_MIN": 0.5,
           "FUNDING_VETO_PCT": 0.05, "FUNDING_GUARDA_PCT": 9.9, "FUNDING_GUARDA_MIN": 0}
    exec(compile(ast.fix_missing_locations(ast.Module(body=nos, type_ignores=[])), "bot", "exec"), esc)
    return esc["_vetos_sinal"]

def sinal(rsi=55, preco=100.0, ema=100.0):
    return {"atr_pct": 1.0, "rsi": rsi, "preco": preco, "ema200_1h": ema,
            "vol_ratio": 1.0, "score": 3, "funding_pct": 0.0, "cruz_ema200": 0}

class Gate(unittest.TestCase):
    def test_buy_rsi70(self):
        v = _vetos()
        self.assertIsNone(v("BUY", sinal(rsi=70)))
        self.assertIn("RSI", v("BUY", sinal(rsi=70.1)))
    def test_sell_rsi30(self):
        v = _vetos()
        self.assertIsNone(v("SELL", sinal(rsi=30)))
        self.assertIn("RSI", v("SELL", sinal(rsi=29.9)))
    def test_dist_ema200(self):
        v = _vetos()
        self.assertIsNone(v("BUY", sinal(preco=105.0)))
        self.assertIn("esticado", v("BUY", sinal(preco=105.1)))
        self.assertIsNone(v("SELL", sinal(preco=95.0)))
        self.assertIn("esticado", v("SELL", sinal(preco=94.9)))
        # contra o esticado nao barra: BUY abaixo da EMA, SELL acima
        self.assertIsNone(v("BUY", sinal(preco=90.0)))
        self.assertIsNone(v("SELL", sinal(preco=110.0)))

# --- vigia: 12 pares, |var24h|>12 fora ---
spec = importlib.util.spec_from_file_location("zeus_vigia", RAIZ / "agentes" / "zeus_vigia.py")
vigia = importlib.util.module_from_spec(spec); spec.loader.exec_module(vigia)

PARES = [c+"USDT" for c in "BTC ETH SOL XRP DOGE ADA AVAX LINK DOT NEAR ATOM UNI ETC FIL APT ARB OP INJ SUI SEI".split()]
VAR = {p: ([30,25,20,15,13][i] if i < 5 else 11 - (i-5)*0.1) for i, p in enumerate(PARES)}

def http_fake(url, params=None, timeout=None):
    params = params or {}
    if url.endswith("/ticker/24hr"):
        return [{"symbol": p, "priceChangePercent": str(VAR[p]),
                 "quoteVolume": "50000000", "lastPrice": "1.0"} for p in PARES]
    if url.endswith("/premiumIndex") and "symbol" not in params:
        return [{"symbol": p, "lastFundingRate": "0.0001"} for p in PARES]
    if url.endswith("/premiumIndex"):
        return {"lastFundingRate": "0.0001", "markPrice": "1.0"}
    if url.endswith("/klines"):
        return [[0, 1.0, 1.001, 0.999, 1.0, 1000.0] for _ in range(300)]
    if url.endswith("/bookTicker"):
        return {"bidPrice": "0.999", "askPrice": "1.001"}
    return None

class Vigia(unittest.TestCase):
    def test_12_sem_pump(self):
        self.assertEqual(vigia.VARREDURA_TOP_ANALISE, 40)
        r = vigia.varredura_leque_20min(http_fake, ["BTCUSDT", "ETHUSDT"], "grupo")
        # 5 pumps >12% descartados; 12 pares elegiveis analisados
        # (vagas BTC/ETH sao pumps descartados da triagem, entram como vaga)
        self.assertEqual(r["analisados_n"], 17)  # 15 elegiveis (cap24) + 2 vagas
        for c in r["candidatos"]:
            self.assertLessEqual(abs(c["variacao_24h_pct"]), 12.0)

if __name__ == "__main__":
    unittest.main()


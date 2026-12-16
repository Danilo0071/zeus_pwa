"""TradFi sem acordo (-4411): vigia/plano nao sugerem nem executam MU/SOXL."""
import importlib.util
import pathlib
import sys
import unittest

BASE = pathlib.Path(__file__).resolve().parents[1]


def _load(nome, caminho):
    spec = importlib.util.spec_from_file_location(nome, caminho)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[nome] = mod
    spec.loader.exec_module(mod)
    return mod


V = _load("zeus_vigia_tradfi", BASE / "agentes" / "zeus_vigia.py")
P = _load("zeus_plano_exec_tradfi", BASE / "agentes" / "zeus_plano_exec.py")


def _ticker(par, var=3.0, vol=5_000_000.0, preco=100.0):
    return {"symbol": par, "priceChangePercent": str(var),
            "quoteVolume": str(vol), "lastPrice": str(preco)}


class TestTradfi(unittest.TestCase):
    def test_denylist_conhecidos(self):
        for par in ("MUUSDT", "SOXLUSDT", "SOXSUSDT", "NVDAUSDT",
                    "TSLAUSDT", "XAUUSDT", "OPENAIUSDT"):
            self.assertTrue(V.eh_tradfi_sem_acordo(par), par)
            self.assertTrue(P.eh_tradfi_sem_acordo(par), par)
        for par in ("BTCUSDT", "1000PEPEUSDT", "INJUSDT", "PAXGUSDT"):
            self.assertFalse(V.eh_tradfi_sem_acordo(par), par)

    def test_universo_exclui_tradfi_estatico_e_dinamico(self):
        def http_get(url, params=None):
            if url.endswith("/ticker/24hr"):
                return [_ticker("MUUSDT"), _ticker("SOXLUSDT"),
                        _ticker("NVDAUSDT"), _ticker("INJUSDT"),
                        _ticker("1000PEPEUSDT"), _ticker("FOOUSDT")]
            if url.endswith("/exchangeInfo"):
                return {"symbols": [
                    {"symbol": "FOOUSDT", "contractType": "TRADFI_PERPETUAL"},
                    {"symbol": "INJUSDT", "contractType": "PERPETUAL"},
                ]}
            if url.endswith("/premiumIndex"):
                return []
            return None
        movers, erro = V.buscar_universo_24h(http_get)
        self.assertFalse(erro)
        pares = [m["par"] for m in movers]
        self.assertEqual(sorted(pares), ["1000PEPEUSDT", "INJUSDT"])

    def test_universo_sem_exchangeinfo_usa_denylist(self):
        def http_get(url, params=None):
            if url.endswith("/ticker/24hr"):
                return [_ticker("MUUSDT"), _ticker("INJUSDT")]
            return None  # exchangeInfo/premiumIndex indisponiveis
        movers, erro = V.buscar_universo_24h(http_get)
        self.assertFalse(erro)
        self.assertEqual([m["par"] for m in movers], ["INJUSDT"])

    def test_carregar_planos_vigia_rejeita_tradfi(self):
        planos = V.carregar_planos({"planos": [
            {"par": "MUUSDT", "lado": "BUY", "zona_min": 768, "zona_max": 772},
            {"par": "1000PEPEUSDT", "lado": "BUY",
             "zona_min": 0.003493, "zona_max": 0.003507},
        ]})
        self.assertEqual([p["par"] for p in planos], ["1000PEPEUSDT"])

    def test_plano_exec_rejeita_tradfi(self):
        base = {"lado": "BUY", "zona_min": 768, "zona_max": 772,
                "stop_pct": 1.5, "tp_pct": 4.5, "margem_max_pct": 20,
                "vol_min": 0.85}
        planos = P.carregar_planos_exec({"planos": [
            dict(base, par="MUUSDT"),
            dict(base, par="INJUSDT", zona_min=4.71, zona_max=4.79),
        ]})
        self.assertEqual([p["par"] for p in planos], ["INJUSDT"])
        ok, motivo, _ = P.avaliar_plano(
            dict(base, par="SOXLUSDT", zona_min=32.3, zona_max=32.7),
            32.5, 2.0, 0.0, 0.10, score=4)
        self.assertFalse(ok)
        self.assertIn("-4411", motivo)

    def test_bot_recusa_aceitar_tradfi(self):
        texto = (BASE / "bot_telegram_loop.py").read_text()
        self.assertIn("ACEITAR recusado", texto)
        self.assertIn("eh_tradfi_sem_acordo", texto)


if __name__ == "__main__":
    unittest.main()

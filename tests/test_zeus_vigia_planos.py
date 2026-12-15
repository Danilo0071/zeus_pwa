"""Testes mock do plano armado no vigia (sem rede, sem bot, sem segredo).

Cenario 15/12: ARB -4,4% repicando p/ zona SELL 0,101-0,103 nunca entra
nos top-6 movers (pumps +20..+46% ocupam a analise funda) -> sem plano,
nenhum candidato ARB; com plano, ARB vira candidato origem=plano_armado.
"""
import importlib.util
import pathlib
import unittest

CAMINHO = pathlib.Path(__file__).resolve().parents[1] / "agentes" / "zeus_vigia.py"
spec = importlib.util.spec_from_file_location("zeus_vigia", CAMINHO)
vigia = importlib.util.module_from_spec(spec)
spec.loader.exec_module(vigia)

PUMPS = ["ICNTUSDT", "BRUSDT", "AIAUSDT", "SYNUSDT", "INITUSDT", "BANKUSDT"]
PRECOS = {p: 1.0 for p in PUMPS}
PRECOS.update({"ARBUSDT": 0.1011, "ENAUSDT": 0.1043, "LTCUSDT": 38.47})
FUNDING = {p: 0.0001 for p in PRECOS}  # +0,01% neutro p/ short


def _klines(preco, n=300):
    # Serie lateral no preco: score misto (~0), como repique/correcao.
    return [[0, preco, preco * 1.001, preco * 0.999, preco, 1000.0]
            for _ in range(n)]


def http_fake(url, params=None, timeout=None):
    params = params or {}
    if url.endswith("/ticker/24hr"):
        dados = [{"symbol": p, "priceChangePercent": str(46 - i * 4),
                  "quoteVolume": "50000000", "lastPrice": str(PRECOS[p])}
                 for i, p in enumerate(PUMPS)]
        dados += [
            {"symbol": "ARBUSDT", "priceChangePercent": "-4.4",
             "quoteVolume": "80000000", "lastPrice": "0.1011"},
            {"symbol": "ENAUSDT", "priceChangePercent": "-0.3",
             "quoteVolume": "90000000", "lastPrice": "0.1043"},
            {"symbol": "LTCUSDT", "priceChangePercent": "-5.0",
             "quoteVolume": "70000000", "lastPrice": "38.47"},
        ]
        return dados
    if url.endswith("/premiumIndex") and "symbol" not in params:
        return [{"symbol": p, "lastFundingRate": str(FUNDING[p])}
                for p in PRECOS]
    if url.endswith("/premiumIndex"):
        par = params["symbol"]
        return {"lastFundingRate": str(FUNDING.get(par, 0.0)),
                "markPrice": str(PRECOS.get(par, 1.0))}
    if url.endswith("/klines"):
        return _klines(PRECOS.get(params["symbol"], 1.0))
    if url.endswith("/bookTicker"):
        preco = PRECOS.get(params["symbol"], 1.0)
        return {"bidPrice": str(preco * 0.999), "askPrice": str(preco * 1.001)}
    return None


PLANO_ARB = {"par": "ARBUSDT", "lado": "SELL", "zona_min": 0.101,
             "zona_max": 0.103, "motivo": "unlock 92,65M, repique rejeitado",
             "expira_em": "2026-12-16T23:59:00-03:00"}
from datetime import datetime, timezone, timedelta
AGORA = datetime(2026,12,15,9,36,tzinfo=timezone(timedelta(hours=-3)))


class TestPlanoArmado(unittest.TestCase):
    def _rodar(self, planos=None):
        return vigia.varredura_leque_20min(
            http_fake, ["ENAUSDT", "LTCUSDT"], "grupo",
            agora=AGORA, memoria={}, planos=planos)

    def test_sem_plano_arb_nunca_candidato(self):
        # Contrato Buffy 15/12: triagem 12 pares (era top-6) — ARB e
        # triado, mas sem plano/score nao vira candidato.
        r = self._rodar()
        self.assertNotIn("ARBUSDT", [c["par"] for c in r["candidatos"]])
        self.assertIn("ARBUSDT", [m["par"] for m in r["top_movers"]])

    def test_com_plano_arb_na_zona_vira_candidato(self):
        r = self._rodar(planos=[PLANO_ARB])
        arb = [c for c in r["candidatos"] if c["par"] == "ARBUSDT"]
        self.assertEqual(len(arb), 1)
        self.assertEqual(arb[0]["lado"], "SELL")
        self.assertEqual(arb[0]["origem"], "plano_armado")
        self.assertAlmostEqual(arb[0]["preco"], 0.1011, places=4)
        self.assertTrue(r["importante"])

    def test_fora_da_zona_nao_candidato(self):
        plano = dict(PLANO_ARB, zona_min=0.105, zona_max=0.107)
        r = self._rodar(planos=[plano])
        self.assertNotIn("ARBUSDT", [c["par"] for c in r["candidatos"]])

    def test_funding_adverso_barra_plano(self):
        FUNDING["ARBUSDT"] = -0.001  # -0,10% contra o short (> veto 0,05)
        try:
            r = self._rodar(planos=[PLANO_ARB])
        finally:
            FUNDING["ARBUSDT"] = 0.0001
        self.assertNotIn("ARBUSDT", [c["par"] for c in r["candidatos"]])

    def test_plano_expirado_e_invalido_fora(self):
        expirado = dict(PLANO_ARB, expira_em="2026-12-14T00:00:00-03:00")
        self.assertEqual(vigia.carregar_planos([expirado], AGORA), [])
        self.assertEqual(vigia.carregar_planos(
            [{"par": "BTWUSDT", "lado": "BUY", "zona_min": 1, "zona_max": 2}],
            AGORA), [])  # fora da demo
        self.assertEqual(vigia.carregar_planos("lixo", AGORA), [])
        self.assertEqual(len(vigia.carregar_planos(
            '{"planos": [' + str(PLANO_ARB).replace("'", '"') + "]}",
            AGORA)), 1)

    def test_sem_planos_comportamento_antigo(self):
        r = self._rodar(planos=None)
        self.assertIn("candidatos", r)
        for c in r["candidatos"]:
            self.assertNotEqual(c.get("origem"), "plano_armado")


if __name__ == "__main__":
    unittest.main()

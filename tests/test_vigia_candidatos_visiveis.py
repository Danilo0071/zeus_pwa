"""Regressao 15/12: plano na zona sem volume (FHE vol 0,73x) virava
candidato_forte e, com corte candidatos[:2] plano-primeiro, escondia
candidato fresco executavel. Plano sem gate vai p/ mira; candidatos
ate 6 executavel-primeiro; mira com cota por origem."""
import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "agentes"))
import zeus_vigia as zv

def _analise(preco, score, vol, dist_res=4.5):
    return {"preco": preco, "score_tecnico": score,
            "componentes": {"ema15m": 1, "ema1h": 1, "rsi": 1, "mom2h": 1},
            "funding_pct": 0.005, "vol_ratio": vol, "rsi_15m": 55.0,
            "atr_15m_pct": 0.8, "dist_resistencia_72h_pct": dist_res,
            "dist_suporte_72h_pct": dist_res, "ema200_dist_pct": 1.0}

class TestCandidatosVisiveis(unittest.TestCase):
    def setUp(self):
        self._uni, self._ana = zv.buscar_universo_24h, zv.analisar_par
        universo = [
            {"par": "FHEUSDT", "preco": 0.02, "variacao_24h_pct": 7.0, "volume_24h_usdt": 8e6, "funding_pct": 0.005},
            {"par": "EULUSDT", "preco": 0.723, "variacao_24h_pct": 2.5, "volume_24h_usdt": 13e6, "funding_pct": -0.23},
            {"par": "INJUSDT", "preco": 4.73, "variacao_24h_pct": 2.0, "volume_24h_usdt": 20e6, "funding_pct": 0.005},
            {"par": "SOLUSDT", "preco": 100.0, "variacao_24h_pct": 3.0, "volume_24h_usdt": 50e6, "funding_pct": 0.005},
        ]
        zv.buscar_universo_24h = lambda http_get: (universo, None)
        analises = {"FHEUSDT": _analise(0.02, 4, 0.73),
                    "EULUSDT": _analise(0.723, 3, 1.13),
                    "INJUSDT": _analise(4.73, 4, 1.20),
                    "SOLUSDT": _analise(100.0, 4, 1.30)}
        zv.analisar_par = lambda http_get, par, agora=None: analises.get(par)

    def tearDown(self):
        zv.buscar_universo_24h, zv.analisar_par = self._uni, self._ana

    def test_plano_sem_volume_vai_mira_e_fresco_aparece(self):
        planos = [
            {"par": "FHEUSDT", "lado": "BUY", "zona_min": 0.0199, "zona_max": 0.0203, "motivo": "FHE 2a vaga"},
            {"par": "EULUSDT", "lado": "BUY", "zona_min": 0.714, "zona_max": 0.724, "motivo": "EUL plano"},
            {"par": "INJUSDT", "lado": "BUY", "zona_min": 4.62, "zona_max": 4.70, "motivo": "INJ correcao"},
        ]
        r = zv.varredura_leque_20min(None, ["EULUSDT", "FHEUSDT"], "grupo", planos=planos)
        pares = [c["par"] for c in r["candidatos"]]
        self.assertIn("SOLUSDT", pares)             # fresco executavel visivel
        self.assertIn("EULUSDT", pares)
        # FHE plano na zona vol 0,73: visivel mas NAO executavel, gate
        # exato, atras de todo executavel (nao esconde fresco).
        fhe = [c for c in r["candidatos"] if c["par"] == "FHEUSDT"]
        self.assertEqual(len(fhe), 1)
        self.assertFalse(fhe[0]["executavel"])
        self.assertEqual(fhe[0]["gate_faltante"], "volume")
        exec_idx = [i for i, c in enumerate(r["candidatos"])
                    if (c.get("vol_ratio") or 0) >= 0.85
                    and (c.get("rr_liq") or 0) >= 1.8]
        self.assertTrue(exec_idx)
        self.assertGreater(pares.index("FHEUSDT"), max(exec_idx))
        for i in exec_idx:
            c = r["candidatos"][i]
            self.assertGreaterEqual(c["vol_ratio"], 0.85)
            self.assertGreaterEqual(c["rr_liq"], 1.8)

if __name__ == "__main__":
    unittest.main()

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "agentes"))
sys.path.insert(0, os.path.dirname(__file__))
from zeus_auto_aceite import auto_aceitar_candidatos, motivo_desqualifica

AGORA = 1798668826  # 30/12/2026 ~19:13 -03
AAVE = {"par": "AAVEUSDT", "lado": "BUY", "score_tecnico": 4,
        "preco": 93.52, "variacao_24h_pct": 3.47, "vol_ratio": 1.35,
        "rr_liq": 3.38, "stop_pct": 1.2, "tp_pct": 4.5,
        "funding_pct": 0.01, "rsi_15m": 56.9, "ema200_dist_pct": 0.13}


class TestAutoAceite(unittest.TestCase):
    def test_aave_qualificada_aceitar_e_plano_sem_espera(self):
        acoes, planos = auto_aceitar_candidatos([AAVE], AGORA, 3)
        self.assertEqual(len(acoes), 1)
        self.assertEqual(acoes[0]["acao"], "ACEITAR")
        self.assertEqual(acoes[0]["vaga"]["par"], "AAVEUSDT")
        self.assertTrue(acoes[0]["vaga"]["motivo"])
        self.assertTrue(acoes[0]["destravar"])
        p = planos[0]
        self.assertLessEqual(p["zona_min"], 93.52)
        self.assertGreaterEqual(p["zona_max"], 93.52)
        self.assertEqual(p["margem_max_pct"], 5)
        self.assertEqual(p["vol_min"], 0.85)
        self.assertEqual(p["origem"], "auto_aceite_interno")
        self.assertTrue(p["validado_interno"])
        self.assertTrue(p["expira_em"] > p["criado_em"])

    def test_fracos_nao_entram(self):
        for campo, valor in (("score_tecnico", 2), ("vol_ratio", 0.5),
                             ("rr_liq", 1.5), ("funding_pct", 0.06),
                             ("spread_pct", 0.2), ("ema200_dist_pct", 4.0)):
            cand = dict(AAVE, **{campo: valor})
            self.assertIsNotNone(motivo_desqualifica(cand), campo)
            self.assertEqual(auto_aceitar_candidatos([cand], AGORA, 3),
                             ([], []), campo)

    def test_sell_alinhado_e_limite_vagas(self):
        sell = dict(AAVE, par="XYZUSDT", lado="SELL", score_tecnico=-4,
                    funding_pct=-0.01, variacao_24h_pct=-3.0,
                    rsi_15m=43.0, ema200_dist_pct=-0.1)
        acoes, planos = auto_aceitar_candidatos([AAVE, sell], AGORA, 1)
        self.assertEqual(len(planos), 1)
        acoes, planos = auto_aceitar_candidatos(
            [sell], AGORA, 3, ja_tem_plano={"XYZUSDT"})
        self.assertEqual(planos, [])


if __name__ == "__main__":
    unittest.main()

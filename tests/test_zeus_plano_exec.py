import json, os, sys, unittest
_AQUI = os.path.dirname(os.path.abspath(__file__))
for _c in (os.path.join(_AQUI, "..", "agentes"), os.path.join(_AQUI, "..", "upload", "agentes")):
    if os.path.isdir(_c):
        sys.path.insert(0, _c); break
import zeus_plano_exec as P

XMR = {"par": "XMRUSDT", "lado": "BUY", "zona_min": 342, "zona_max": 349,
       "stop_pct": 1.5, "tp_pct": 3.1, "margem_max_pct": 20, "vol_min": 0.85,
       "expira_em": "2026-12-16T23:59:00-03:00", "motivo": "reserva"}

class TestPlanoExec(unittest.TestCase):
    def test_xmr_na_zona_aprova_com_score_fresco(self):
        planos = P.carregar_planos_exec(json.dumps({"planos": [XMR]}), agora_ts=0)
        self.assertEqual(len(planos), 1)
        ok, motivo, rr = P.avaliar_plano(planos[0], 345.17, 1.0, 0.0100, 0.13, score=2)
        self.assertTrue(ok, motivo); self.assertGreaterEqual(rr, 1.8)

    def test_fora_zona_vol_funding_rr_barran(self):
        pl = P.carregar_planos_exec({"planos": [XMR]}, agora_ts=0)[0]
        self.assertFalse(P.avaliar_plano(pl, 353, 1.0, 0.01, 0.13, score=2)[0])
        self.assertFalse(P.avaliar_plano(pl, 345, 0.70, 0.01, 0.13, score=2)[0])
        self.assertFalse(P.avaliar_plano(pl, 345, 1.0, 0.06, 0.13, score=2)[0])
        self.assertFalse(P.avaliar_plano(pl, 345, 1.0, 0.01, 0.40, score=2)[0])
        self.assertFalse(P.avaliar_plano(pl, 345, None, 0.01, 0.13, score=2)[0])

    def test_formato_antigo_sem_numeros_descartado(self):
        antigo = {"par": "XMRUSDT", "lado": "BUY", "zona_min": 342, "zona_max": 349,
                  "motivo": "stop 1,5 tp 3,1 margem 20"}
        self.assertEqual(P.carregar_planos_exec({"planos": [antigo]}, agora_ts=0), [])

    def test_expirado_e_invalido_descartados(self):
        exp = dict(XMR, expira_em="2020-01-01T00:00:00-03:00")
        self.assertEqual(P.carregar_planos_exec({"planos": [exp]}, agora_ts=2_000_000_000), [])
        self.assertEqual(P.carregar_planos_exec("lixo"), [])
        self.assertEqual(P.carregar_planos_exec(None), [])

    def test_sell_funding_adverso(self):
        arb = dict(XMR, par="ARBUSDT", lado="SELL", zona_min=0.101, zona_max=0.103, tp_pct=4.5)
        pl = P.carregar_planos_exec({"planos": [arb]}, agora_ts=0)[0]
        self.assertTrue(P.avaliar_plano(pl, 0.102, 0.9, 0.002, 0.13, score=-2)[0])
        self.assertFalse(P.avaliar_plano(pl, 0.102, 0.9, -0.06, 0.13, score=-2)[0])

class TestVagaTroca(unittest.TestCase):
    # ENA na zona fora do leque XMR+STRK: sai a vaga mais fraca.
    def test_ena_fora_leque_sai_mais_fraca(self):
        sai = P.escolher_vaga_troca(
            ["XMRUSDT", "STRKUSDT"], set(), set(),
            {"XMRUSDT": -2, "STRKUSDT": 4},
            {"ENAUSDT", "XMRUSDT", "STRKUSDT"})
        self.assertEqual(sai, "XMRUSDT")

    def test_nunca_troca_posicao_nem_travada(self):
        sai = P.escolher_vaga_troca(
            ["XMRUSDT", "STRKUSDT"], {"XMRUSDT"}, set(),
            {"XMRUSDT": 0, "STRKUSDT": 4}, {"XMRUSDT", "STRKUSDT"})
        self.assertEqual(sai, "STRKUSDT")
        self.assertIsNone(P.escolher_vaga_troca(
            ["XMRUSDT", "STRKUSDT"], {"XMRUSDT"}, {"STRKUSDT"},
            {"XMRUSDT": 0, "STRKUSDT": 0}, set()))

    def test_sem_plano_sai_antes_de_plano_armado(self):
        sai = P.escolher_vaga_troca(
            ["LTCUSDT", "STRKUSDT"], set(), set(),
            {"LTCUSDT": 4, "STRKUSDT": 1}, {"STRKUSDT"})
        self.assertEqual(sai, "LTCUSDT")

    def test_score_desconhecido_nao_despeja_no_escuro(self):
        sai = P.escolher_vaga_troca(
            ["XMRUSDT", "STRKUSDT"], set(), set(),
            {"STRKUSDT": 1}, set())
        self.assertEqual(sai, "STRKUSDT")
        self.assertIsNone(P.escolher_vaga_troca([], set(), set(), {}, set()))

    def test_ena_na_zona_aprova(self):
        ena = dict(XMR, par="ENAUSDT", zona_min=0.098, zona_max=0.099,
                   margem_max_pct=25)
        pl = P.carregar_planos_exec({"planos": [ena]}, agora_ts=0)[0]
        ok, motivo, rr = P.avaliar_plano(pl, 0.0987, 1.0, 0.005, 0.13, score=2)
        self.assertTrue(ok, motivo); self.assertGreaterEqual(rr, 1.8)
        self.assertFalse(P.avaliar_plano(pl, 0.0987, 0.7, 0.005, 0.13, score=2)[0])

    def test_wiring_bot_v2(self):
        caminho = os.path.join(_AQUI, "..", "bot_telegram_loop.py")
        if not os.path.isfile(caminho):
            self.skipTest("bot nao ao lado do teste")
        with open(caminho, encoding="utf-8") as _f:
            fonte = _f.read()
        self.assertIn("escolher_vaga_troca", fonte)
        self.assertIn("zona_pos_troca", fonte)
        self.assertNotIn("if par not in leque or par in abertos:", fonte)

if __name__ == "__main__":
    unittest.main()

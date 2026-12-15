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
    def test_xmr_na_zona_aprova_sem_score(self):
        planos = P.carregar_planos_exec(json.dumps({"planos": [XMR]}), agora_ts=0)
        self.assertEqual(len(planos), 1)
        ok, motivo, rr = P.avaliar_plano(planos[0], 345.17, 1.0, 0.0100, 0.13)
        self.assertTrue(ok, motivo); self.assertGreaterEqual(rr, 1.8)

    def test_fora_zona_vol_funding_rr_barran(self):
        pl = P.carregar_planos_exec({"planos": [XMR]}, agora_ts=0)[0]
        self.assertFalse(P.avaliar_plano(pl, 353, 1.0, 0.01, 0.13)[0])
        self.assertFalse(P.avaliar_plano(pl, 345, 0.70, 0.01, 0.13)[0])
        self.assertFalse(P.avaliar_plano(pl, 345, 1.0, 0.06, 0.13)[0])
        self.assertFalse(P.avaliar_plano(pl, 345, 1.0, 0.01, 0.40)[0])
        self.assertFalse(P.avaliar_plano(pl, 345, None, 0.01, 0.13)[0])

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
        self.assertTrue(P.avaliar_plano(pl, 0.102, 0.9, 0.002, 0.13)[0])
        self.assertFalse(P.avaliar_plano(pl, 0.102, 0.9, -0.06, 0.13)[0])

if __name__ == "__main__":
    unittest.main()

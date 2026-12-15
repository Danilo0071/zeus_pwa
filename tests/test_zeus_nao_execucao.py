import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "agentes"))
import zeus_nao_execucao as NE

class TestNaoExecucao(unittest.TestCase):
    def test_strk_margem25_stop3_limitado_ao_teto(self):
        # Hipotese bruta: margem25% x lev2 x stop3% = risco 70,2 > teto 18,72
        saldo = 4680.77
        risco_bruto = saldo * 0.25 * 2 * 0.03
        self.assertAlmostEqual(risco_bruto, 70.21, places=1)
        self.assertAlmostEqual(NE.risco_limitado_ao_teto(saldo, risco_bruto),
                               saldo * 0.004, places=6)
    def test_r_grande_atual_ja_abaixo_do_teto(self):
        # Codigo atual: margem_max>20 => R=0,30% saldo = 14,04 < 18,72
        self.assertAlmostEqual(NE.risco_limitado_ao_teto(4680.77, 4680.77*0.003),
                               4680.77*0.003, places=6)
    def test_margem_segura_stop3(self):
        # 0,40% / (2 x 3%) = 6,67% de margem
        self.assertAlmostEqual(NE.margem_segura_pct(4680.77, 3.0), 6.6667, places=3)
    def test_evento_com_gate_e_valores(self):
        gravados, avisos = [], []
        ev = NE.registrar("PT-20261215-105328-8DF7", "STRKUSDT", "BUY",
                          "revalidacao", "preco mudou",
                          {"margem_max_pct": 25, "stop_pct": 3.0},
                          gravar=gravados.append, notificar=avisos.append)
        self.assertEqual(ev["tipo"], "nao_execucao")
        self.assertEqual(ev["gate"], "revalidacao")
        self.assertEqual(gravados, [ev]); self.assertEqual(avisos, [ev])
    def test_callback_quebrado_nao_levanta(self):
        def boom(ev): raise RuntimeError("b2 fora")
        ev = NE.registrar("J", "STRKUSDT", "BUY", "spread", "x", gravar=boom)
        self.assertEqual(ev["gate"], "spread")
    def test_valores_invalidos(self):
        self.assertEqual(NE.risco_limitado_ao_teto(0, 10), 0.0)
        self.assertEqual(NE.risco_limitado_ao_teto(100, None), 0.0)

if __name__ == "__main__":
    unittest.main()

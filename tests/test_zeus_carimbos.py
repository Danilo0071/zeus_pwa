import unittest
from datetime import datetime, timezone, timedelta
from agentes.zeus_carimbos import (
    carimbar_sinal,
    carimbar_aprovacao,
    carimbar_posicao,
)

class TestZeusCarimbos(unittest.TestCase):
    def setUp(self):
        # instante base fixo em UTC
        self.base = datetime(2023, 1, 1, 12, 0, 0, tzinfo=timezone.utc)

    def test_sinal(self):
        sinal = carimbar_sinal(self.base)
        self.assertEqual(sinal["t_sinal"], self.base.isoformat())
        esperado_sp = self.base.astimezone(
            __import__("zoneinfo").ZoneInfo("America/Sao_Paulo")
        ).isoformat()
        self.assertEqual(sinal["t_sinal_sp"], esperado_sp)

    def _aprovacao_helper(self, delta_ms, esperado_dentro):
        aprox = self.base + timedelta(milliseconds=delta_ms)
        sinal = carimbar_sinal(self.base)
        aprov = carimbar_aprovacao(sinal["t_sinal"], aprox)
        self.assertEqual(aprov["dt_ms"], delta_ms)
        self.assertEqual(aprov["dentro_limite"], esperado_dentro)
        self.assertEqual(aprov["t_aprovacao"], aprox.isoformat())
        esperado_sp = aprox.astimezone(
            __import__("zoneinfo").ZoneInfo("America/Sao_Paulo")
        ).isoformat()
        self.assertEqual(aprov["t_aprovacao_sp"], esperado_sp)
        return aprov

    def test_aprovacao_250(self):
        self._aprovacao_helper(250, True)

    def test_aprovacao_1000(self):
        self._aprovacao_helper(1000, True)

    def test_aprovacao_1001(self):
        self._aprovacao_helper(1001, False)

    def test_posicao(self):
        # sinal e aprovação com diferença de 250 ms
        sinal = carimbar_sinal(self.base)
        aprov = carimbar_aprovacao(sinal["t_sinal"], self.base + timedelta(milliseconds=250))
        pos = carimbar_posicao(
            sinal["t_sinal"],
            aprov["t_aprovacao"],
            preco_entrada=0,  # valor irrelevante para contrato
            pico=100,
            preco_atual=92,
        )
        self.assertEqual(pos["dt_ms"], 250)
        self.assertAlmostEqual(pos["devolucao_pct"], 8.00)
        # verifica presença das chaves de fuso horário
        self.assertIn("t_posicao", pos)
        self.assertIn("t_posicao_sp", pos)
        # verifica que o timestamp está em UTC
        utc_dt = datetime.fromisoformat(pos["t_posicao"]).tzinfo
        self.assertEqual(utc_dt, timezone.utc)

if __name__ == "__main__":
    unittest.main()

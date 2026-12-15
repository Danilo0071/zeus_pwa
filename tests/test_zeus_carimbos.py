import unittest
from datetime import datetime, timezone, timedelta
from zoneinfo import ZoneInfo

from agentes.zeus_carimbos import (
    LIMITE_DT_MS,
    carimbar_sinal,
    carimbar_aprovacao,
    carimbar_posicao,
)

class TestZeusCarimbos(unittest.TestCase):
    def setUp(self):
        # instante base fixo em UTC
        self.base = datetime(2023, 1, 1, 12, 0, 0, tzinfo=timezone.utc)

    def test_carimbar_sinal(self):
        sinal = carimbar_sinal(self.base)
        self.assertEqual(sinal["t_sinal"], self.base.isoformat())
        self.assertEqual(
            sinal["t_sinal_sp"],
            self.base.astimezone(ZoneInfo("America/Sao_Paulo")).isoformat(),
        )

    def test_carimbar_aprovacao_250ms(self):
        sinal = carimbar_sinal(self.base)
        aprova = carimbar_aprovacao(
            sinal["t_sinal"], self.base + timedelta(milliseconds=250)
        )
        self.assertEqual(aprova["dt_ms"], 250)
        self.assertTrue(aprova["dentro_limite"])

    def test_carimbar_aprovacao_limite(self):
        sinal = carimbar_sinal(self.base)
        # exatamente 1000 ms
        aprova_1000 = carimbar_aprovacao(
            sinal["t_sinal"], self.base + timedelta(milliseconds=1000)
        )
        self.assertEqual(aprova_1000["dt_ms"], 1000)
        self.assertTrue(aprova_1000["dentro_limite"])
        # 1001 ms deve estar fora do limite
        aprova_1001 = carimbar_aprovacao(
            sinal["t_sinal"], self.base + timedelta(milliseconds=1001)
        )
        self.assertEqual(aprova_1001["dt_ms"], 1001)
        self.assertFalse(aprova_1001["dentro_limite"])

    def test_carimbar_posicao_devolucao(self):
        sinal = carimbar_sinal(self.base)
        aprova = carimbar_aprovacao(
            sinal["t_sinal"], self.base + timedelta(milliseconds=250)
        )
        # preço de entrada 100, pico 100, preço atual 92 → devolução 8,00%
        pos = carimbar_posicao(
            sinal["t_sinal"],
            aprova["t_aprovacao"],
            preco_entrada=100.0,
            pico=100.0,
            preco_atual=92.0,
            agora=self.base + timedelta(seconds=10),
        )
        self.assertEqual(pos["devolucao_pct"], 8.00)
        self.assertEqual(pos["dt_ms"], 250)
        # Verifica timestamps SP
        self.assertEqual(
            pos["t_posicao_sp"],
            (self.base + timedelta(seconds=10)).astimezone(ZoneInfo("America/Sao_Paulo")).isoformat(),
        )

    def test_iso_format_timezone(self):
        # Garante que os offsets são corretos (UTC+00:00 e UTC-03:00)
        sinal = carimbar_sinal(self.base)
        self.assertTrue(sinal["t_sinal"].endswith("+00:00"))
        self.assertTrue(sinal["t_sinal_sp"].endswith("-03:00"))

if __name__ == "__main__":
    unittest.main()

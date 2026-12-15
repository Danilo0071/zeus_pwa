import unittest
import datetime
from zoneinfo import ZoneInfo

from agentes.zeus_carimbos import (
    LIMITE_DT_MS,
    carimbar_sinal,
    carimbar_aprovacao,
    carimbar_posicao,
)


def _iso(dt: datetime.datetime) -> str:
    """Converte datetime para ISO 8601 em UTC (usado nos testes)."""
    return dt.astimezone(datetime.timezone.utc).isoformat()


class TestZeusCarimbos(unittest.TestCase):
    def test_sinal_sp_timezone(self):
        # Sinal gerado agora, verificamos apenas que o ISO contém o offset -03:00
        sinal = carimbar_sinal()
        self.assertIn("-03:00", sinal["iso_sp"])
        self.assertIn("+00:00", sinal["iso_utc"])

    def test_aprovacao_dentro_limite_250ms(self):
        t_sinal = datetime.datetime(2023, 1, 1, 12, 0, 0, tzinfo=datetime.timezone.utc)
        t_aprov = t_sinal + datetime.timedelta(milliseconds=250)
        aprov = carimbar_aprovacao(_iso(t_sinal), agora=t_aprov)
        self.assertEqual(aprov["dt_ms"], 250)
        self.assertTrue(aprov["dentro_limite"])

    def test_aprovacao_dentro_limite_1000ms(self):
        t_sinal = datetime.datetime(2023, 1, 1, 12, 0, 0, tzinfo=datetime.timezone.utc)
        t_aprov = t_sinal + datetime.timedelta(milliseconds=1000)
        aprov = carimbar_aprovacao(_iso(t_sinal), agora=t_aprov)
        self.assertEqual(aprov["dt_ms"], 1000)
        self.assertTrue(aprov["dentro_limite"])

    def test_aprovacao_fora_limite_1001ms(self):
        t_sinal = datetime.datetime(2023, 1, 1, 12, 0, 0, tzinfo=datetime.timezone.utc)
        t_aprov = t_sinal + datetime.timedelta(milliseconds=1001)
        aprov = carimbar_aprovacao(_iso(t_sinal), agora=t_aprov)
        self.assertEqual(aprov["dt_ms"], 1001)
        self.assertFalse(aprov["dentro_limite"])

    def test_posicao_calculos(self):
        t_sinal = datetime.datetime(2023, 1, 1, 12, 0, 0, tzinfo=datetime.timezone.utc)
        t_aprov = t_sinal + datetime.timedelta(milliseconds=250)
        preco_entrada = 100.0
        pico = 100.0
        preco_atual = 92.0
        pos = carimbar_posicao(
            _iso(t_sinal),
            _iso(t_aprov),
            preco_entrada,
            pico,
            preco_atual,
        )
        self.assertEqual(pos["dt_ms"], 250)
        self.assertEqual(pos["pico"], pico)
        self.assertAlmostEqual(pos["devolucao_pct"], 8.00)


if __name__ == "__main__":
    unittest.main()

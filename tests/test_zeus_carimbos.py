import unittest
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from agentes.zeus_carimbos import (
    carimbar_sinal,
    carimbar_aprovacao,
    carimbar_posicao,
    LIMITE_DT_MS,
)

BASE_UTC = datetime(2023, 1, 1, 12, 0, 0, tzinfo=ZoneInfo("UTC"))


def iso_utc(dt: datetime) -> str:
    return dt.astimezone(ZoneInfo("UTC")).isoformat()

def iso_sp(dt: datetime) -> str:
    return dt.astimezone(ZoneInfo("America/Sao_Paulo")).isoformat()


class TestZeusCarimbos(unittest.TestCase):
    def test_sinal_iso_strings(self):
        sinal = BASE_UTC
        res = carimbar_sinal(sinal)
        self.assertEqual(res["t_sinal"], iso_utc(sinal))
        self.assertEqual(res["t_sinal_sp"], iso_sp(sinal))

    def test_aprovacao_250ms_dentro_limite(self):
        sinal = BASE_UTC
        aprov = sinal + timedelta(milliseconds=250)
        res = carimbar_aprovacao(sinal, aprov)
        self.assertEqual(res["t_aprovacao"], iso_utc(aprov))
        self.assertEqual(res["t_aprovacao_sp"], iso_sp(aprov))
        self.assertEqual(res["dt_ms"], 250)
        self.assertTrue(res["dentro_limite"])

    def test_aprovacao_1000ms_dentro_limite(self):
        sinal = BASE_UTC
        aprov = sinal + timedelta(milliseconds=1000)
        res = carimbar_aprovacao(sinal, aprov)
        self.assertEqual(res["dt_ms"], 1000)
        self.assertTrue(res["dentro_limite"])

    def test_aprovacao_1001ms_fora_limite(self):
        sinal = BASE_UTC
        aprov = sinal + timedelta(milliseconds=1001)
        res = carimbar_aprovacao(sinal, aprov)
        self.assertEqual(res["dt_ms"], 1001)
        self.assertFalse(res["dentro_limite"])

    def test_posicao_calculos(self):
        sinal = BASE_UTC
        aprov = sinal + timedelta(milliseconds=250)
        pico = 100.0
        preco_atual = 92.0
        res = carimbar_posicao(sinal, aprov, pico, preco_atual)
        self.assertEqual(res["t_posicao"], iso_utc(aprov))
        self.assertEqual(res["t_posicao_sp"], iso_sp(aprov))
        self.assertEqual(res["dt_ms"], 250)
        self.assertTrue(res["dentro_limite"])
        self.assertEqual(res["devolucao_pct"], 8.00)
        self.assertEqual(res["pico"], pico)

if __name__ == "__main__":
    unittest.main()

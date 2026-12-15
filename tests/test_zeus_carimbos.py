import unittest
from datetime import datetime, timezone, timedelta

from agentes.zeus_carimbos import (
    carimbar_sinal,
    carimbar_aprovacao,
    carimbar_posicao,
    delta_t,
    limite_t,
    horario_brasilia,
)


class TestZeusCarimbos(unittest.TestCase):
    def test_carimbar_conversao(self):
        # 1 segundo = 1000 ms
        ts_ms = 1_640_995_200_000  # corresponde a 2022-01-01 00:00:00 UTC
        esperado = datetime(2022, 1, 1, 0, 0, 0, tzinfo=timezone.utc)
        self.assertEqual(carimbar_sinal(ts_ms), esperado)
        self.assertEqual(carimbar_aprovacao(ts_ms), esperado)
        self.assertEqual(carimbar_posicao(ts_ms), esperado)

    def test_delta_t_arredondamento(self):
        sinal = datetime(2022, 1, 1, 0, 0, 0, tzinfo=timezone.utc)
        # Aprovação 1001 ms depois
        aprov = sinal + timedelta(milliseconds=1001)
        self.assertEqual(delta_t(sinal, aprov), 1001)
        # Aprovação 1000.4 ms depois → deve arredondar para 1000
        aprov = sinal + timedelta(milliseconds=1000.4)
        self.assertEqual(delta_t(sinal, aprov), 1000)
        # Aprovação 1000.6 ms depois → deve arredondar para 1001
        aprov = sinal + timedelta(milliseconds=1000.6)
        self.assertEqual(delta_t(sinal, aprov), 1001)

    def test_limite_t(self):
        sinal = datetime(2022, 1, 1, 12, 0, 0, tzinfo=timezone.utc)
        limite = limite_t(sinal, 2500)  # +2.5 segundos
        esperado = sinal + timedelta(milliseconds=2500)
        self.assertEqual(limite, esperado)

    def test_horario_brasilia(self):
        utc = datetime(2022, 6, 1, 15, 0, 0, tzinfo=timezone.utc)
        br = horario_brasilia(utc)
        # Em junho, Brasília está em UTC‑3
        self.assertEqual(br.utcoffset(), timedelta(hours=-3))
        self.assertEqual(br.hour, 12)

    def test_carimbar_aprovacao_limite(self):
        # Caso limite de 1000 ms: aprovação exatamente no limite deve ser aceito
        sinal_ms = 1_640_995_200_000
        aprov_ms = sinal_ms + 1000
        sinal = carimbar_sinal(sinal_ms)
        aprov = carimbar_aprovacao(aprov_ms)
        self.assertEqual(delta_t(sinal, aprov), 1000)


if __name__ == '__main__':
    unittest.main()

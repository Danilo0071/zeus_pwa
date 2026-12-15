import datetime
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from agentes.zeus_carimbos import LIMITE_DT_MS
from agentes.zeus_carimbos_fluxo import registrar_fluxo

UTC = datetime.timezone.utc
T0 = datetime.datetime(2026, 12, 15, 13, 0, 0, tzinfo=UTC)


class TestRegistrarFluxo(unittest.TestCase):
    def test_limite_contrato_1000(self):
        self.assertEqual(LIMITE_DT_MS, 1000)

    def test_dentro_limite_250ms_e_devolucao(self):
        r = registrar_fluxo(100.0, 100.0, 92.0,
                            agora_sinal=T0,
                            agora_aprovacao=T0 + datetime.timedelta(milliseconds=250),
                            agora_posicao=T0 + datetime.timedelta(seconds=5))
        self.assertEqual(r["dt_ms"], 250)
        self.assertTrue(r["dentro_limite"])
        self.assertEqual(r["devolucao_pct"], 8.0)
        self.assertIn("t_sinal_sp", r)

    def test_fronteira_1000_dentro_1001_fora_sem_excecao(self):
        for ms, esperado in ((1000, True), (1001, False)):
            r = registrar_fluxo(100.0, 110.0, 110.0,
                                agora_sinal=T0,
                                agora_aprovacao=T0 + datetime.timedelta(milliseconds=ms))
            self.assertEqual(r["dt_ms"], ms)
            self.assertEqual(r["dentro_limite"], esperado)
            self.assertEqual(r["devolucao_pct"], 0.0)

    def test_sink_recebe_e_falha_nao_propaga(self):
        vistos = []
        registrar_fluxo(1.0, 1.0, 1.0, agora_sinal=T0, agora_aprovacao=T0,
                        sink=vistos.append)
        self.assertEqual(len(vistos), 1)
        r = registrar_fluxo(1.0, 1.0, 1.0, agora_sinal=T0, agora_aprovacao=T0,
                            sink=lambda _: 1 / 0)
        self.assertTrue(r["dentro_limite"])


if __name__ == "__main__":
    unittest.main()

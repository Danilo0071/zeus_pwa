# -*- coding: utf-8 -*-
import unittest
from agentes.zeus_carimbos import carimbar_sinal_aprovacao_posicao


class TestCarimbosBuffy(unittest.TestCase):
    def test_dentro_limite_positivo(self):
        result = carimbar_sinal_aprovacao_posicao(250)
        self.assertTrue(result["dentro_limite"])
        self.assertEqual(result["dt_ms"], 250)

    def test_dentro_limite_borda(self):
        result = carimbar_sinal_aprovacao_posicao(1000)
        self.assertTrue(result["dentro_limite"])
        result = carimbar_sinal_aprovacao_posicao(-1000)
        self.assertTrue(result["dentro_limite"])

    def test_fora_limite(self):
        result = carimbar_sinal_aprovacao_posicao(1001)
        self.assertFalse(result["dentro_limite"])
        result = carimbar_sinal_aprovacao_posicao(-1001)
        self.assertFalse(result["dentro_limite"])

    def test_campos_esperados(self):
        result = carimbar_sinal_aprovacao_posicao(0)
        expected_keys = {"dentro_limite", "dt_ms", "utc", "sp", "pico", "devolucao"}
        self.assertSetEqual(set(result.keys()), expected_keys)
        self.assertIsInstance(result["utc"], str)
        self.assertIsInstance(result["pico"], float)
        self.assertIsInstance(result["devolucao"], float)


if __name__ == "__main__":
    unittest.main()

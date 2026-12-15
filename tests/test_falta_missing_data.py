import unittest

# Aplica o patch antes de importar a função a ser testada
import agentes.rotina_0700_patch  # noqa: F401

from agentes.rotina_0700 import calcula_falta


class TestFaltaMissingData(unittest.TestCase):
    def test_missing_meta(self):
        dados = {'resultado': 150}
        self.assertIsNone(calcula_falta(dados))

    def test_missing_resultado(self):
        dados = {'meta': 300}
        self.assertIsNone(calcula_falta(dados))

    def test_both_missing(self):
        dados = {}
        self.assertIsNone(calcula_falta(dados))

    def test_valid_values(self):
        dados = {'meta': 300, 'resultado': 150}
        self.assertEqual(calcula_falta(dados), 150.0)


if __name__ == '__main__':
    unittest.main()

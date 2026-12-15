import unittest
from agentes.lotse import Lotse


class TestLotse(unittest.TestCase):
    def test_instancia(self):
        agente = Lotse()
        self.assertIsInstance(agente, Lotse)

    def test_executar(self):
        agente = Lotse()
        resultado = agente.executar()
        self.assertEqual(resultado, "Lotse executado com sucesso")


if __name__ == "__main__":
    unittest.main()

import unittest
from agentes.lotse import lotse

class TestLotse(unittest.TestCase):
    def test_apresentacao(self):
        esperado = "Olá, eu sou o Lotse, agente de revisão leve de propostas."
        self.assertEqual(lotse.apresentar(), esperado)

if __name__ == "__main__":
    unittest.main()

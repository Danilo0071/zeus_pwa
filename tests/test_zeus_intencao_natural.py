import unittest
from agentes.zeus_intencao_natural import extrair_intencao

class TestIntencaoNatural(unittest.TestCase):
    def test_verbo_presente(self):
        self.assertEqual(extrair_intencao("Eu quero saber o tempo"), "quero")

    def test_sem_verbo(self):
        self.assertEqual(extrair_intencao("Tempo está bom"), "tempo está bom")

    def test_com_pontuacao(self):
        self.assertEqual(extrair_intencao("Precisamos, de ajuda!"), "precisamos")

    def test_case_insensitive(self):
        self.assertEqual(extrair_intencao("GOSTARIA de café"), "gostaria")

if __name__ == "__main__":
    unittest.main()

import unittest
from agentes.zeus_intencao_natural import classificar_intencao

class TestIntencaoNatural(unittest.TestCase):
    def test_saudacao(self):
        self.assertEqual(classificar_intencao("Oi, tudo bem?"), "saudacao")
        self.assertEqual(classificar_intencao("Bom dia!"), "saudacao")

    def test_despedida(self):
        self.assertEqual(classificar_intencao("Até logo, pessoal."), "despedida")
        self.assertEqual(classificar_intencao("Tchau!"), "despedida")

    def test_pedido(self):
        self.assertEqual(classificar_intencao("Por favor, me dê água."), "pedido")
        self.assertEqual(classificar_intencao("Preciso de ajuda."), "pedido")

    def test_outro(self):
        self.assertEqual(classificar_intencao("O céu está azul."), "outro")
        self.assertEqual(classificar_intencao("12345"), "outro")

if __name__ == "__main__":
    unittest.main()

import unittest
from agentes.resposta_rapida import resposta_rapida

class TestRespostaRapida(unittest.TestCase):
    def test_resposta_basica(self):
        self.assertEqual(resposta_rapida("teste"), "Recebido: teste")

    def test_vazio(self):
        self.assertEqual(resposta_rapida(""), "Recebido: ")

    def test_espacos(self):
        self.assertEqual(resposta_rapida("  hello  "), "Recebido:   hello  ")

if __name__ == "__main__":
    unittest.main()

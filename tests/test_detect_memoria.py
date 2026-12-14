import unittest
from agentes.detect_memoria import detectar_memoria

class TestDetectarMemoria(unittest.TestCase):
    def test_fato_simples(self):
        frase = "O céu é azul."
        esperado = {"type": "fact", "value": "O céu é azul."}
        self.assertEqual(detectar_memoria(frase), esperado)

    def test_preferencia(self):
        frase = "Eu prefiro chá quente."
        esperado = {"type": "preference", "value": "chá quente"}
        self.assertEqual(detectar_memoria(frase), esperado)

    def test_sem_correspondencia(self):
        frase = "Bla bla sem sentido"
        self.assertIsNone(detectar_memoria(frase))

    def test_fato_sem_pontuacao(self):
        frase = "A terra é redonda"
        esperado = {"type": "fact", "value": "A terra é redonda"}
        self.assertEqual(detectar_memoria(frase), esperado)

    def test_preferencia_com_variacao(self):
        frase = "Quero pizza de pepperoni"
        esperado = {"type": "preference", "value": "pizza de pepperoni"}
        self.assertEqual(detectar_memoria(frase), esperado)

if __name__ == "__main__":
    unittest.main()

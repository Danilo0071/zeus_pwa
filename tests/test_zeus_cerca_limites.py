import unittest
from agentes.zeus_cerca_encolhimento import avaliar_encolhimento


class TestAvaliacaoEncolhimento(unittest.TestCase):
    def test_caso_aprovado_1(self):
        self.assertTrue(avaliar_encolhimento(100, 80, 50))

    def test_caso_reprovado_1(self):
        self.assertFalse(avaliar_encolhimento(100, 79, 0))

    def test_caso_reprovado_2(self):
        self.assertFalse(avaliar_encolhimento(200, 170, 31))

    def test_caso_aprovado_2(self):
        self.assertTrue(avaliar_encolhimento(200, 170, 30))

    def test_caso_aprovado_3(self):
        self.assertTrue(avaliar_encolhimento(99, 1, 98))


if __name__ == "__main__":
    unittest.main()

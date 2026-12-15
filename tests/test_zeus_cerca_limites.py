import unittest
from agentes.zeus_cerca_encolhimento import avaliar_encolhimento


class TestZeusCercaLimites(unittest.TestCase):
    def test_ok(self):
        ok, erro = avaliar_encolhimento(atual=100, novo=80, delecoes=0)
        self.assertTrue(ok)
        self.assertEqual(erro, "")

    def test_reprova_novo_menor_80_percent(self):
        ok, erro = avaliar_encolhimento(atual=100, novo=79, delecoes=0)
        self.assertFalse(ok)
        self.assertEqual(erro, "encolhimento")

    def test_reprova_delecoes_excedidas(self):
        ok, erro = avaliar_encolhimento(atual=100, novo=100, delecoes=51)
        self.assertFalse(ok)
        self.assertEqual(erro, "encolhimento")

    def test_atual_menor_100(self):
        ok, erro = avaliar_encolhimento(atual=99, novo=10, delecoes=999)
        self.assertTrue(ok)
        self.assertEqual(erro, "")


if __name__ == "__main__":
    unittest.main()

import unittest

from agentes.zeus_cerca_encolhimento import avaliar_encolhimento


class TestAvaliacaoEncolhimento(unittest.TestCase):
    def test_reprova_encolhimento(self):
        # Caso onde o novo valor é muito menor que 80% do atual
        resultado = avaliar_encolhimento(atual=711, novo=31, delecoes=704)
        self.assertFalse(resultado["ok"])
        self.assertEqual(resultado["erro_codigo"], "encolhimento")

    def test_aprova_sem_violacao(self):
        # Novo valor acima de 80% e sem deleções excessivas
        resultado = avaliar_encolhimento(atual=711, novo=715, delecoes=0)
        self.assertTrue(resultado["ok"])
        self.assertEqual(resultado["erro_codigo"], "")

    def test_aprova_valor_atual_pequeno(self):
        # Quando o valor atual é menor que 100 a regra não se aplica
        resultado = avaliar_encolhimento(atual=50, novo=10, delecoes=40)
        self.assertTrue(resultado["ok"])
        self.assertEqual(resultado["erro_codigo"], "")


if __name__ == "__main__":
    unittest.main()

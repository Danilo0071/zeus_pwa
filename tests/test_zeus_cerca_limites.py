import unittest

# Importa a função a ser testada. Ajuste o caminho caso o módulo esteja em outro lugar.
from agentes.zeus_cerca_encolhimento import avaliar_encolhimento

class TestZeusCercaLimites(unittest.TestCase):
    """Testes unitários para a função ``avaliar_encolhimento``.

    A função deve retornar um ``dict`` contendo, no mínimo, as chaves:
    ``ok``, ``erro_codigo``, ``piso`` e ``teto``.
    """

    def test_resultado_estrutura(self):
        """Verifica se o retorno possui a estrutura esperada."""
        resultado = avaliar_encolhimento(valor=10, piso=5, teto=15)
        self.assertIsInstance(resultado, dict)
        for chave in ("ok", "erro_codigo", "piso", "teto"):
            self.assertIn(chave, resultado)

    def test_dentro_dos_limites(self):
        """Valor dentro dos limites deve resultar em ``ok`` True."""
        resultado = avaliar_encolhimento(valor=10, piso=5, teto=15)
        self.assertTrue(resultado["ok"], "Valor dentro do intervalo deve ser aceito")
        self.assertEqual(resultado["piso"], 5)
        self.assertEqual(resultado["teto"], 15)
        self.assertIsNone(resultado["erro_codigo"], "Não deve haver código de erro quando ok=True")

    def test_acima_do_teto(self):
        """Valor acima do teto deve resultar em ``ok`` False."""
        resultado = avaliar_encolhimento(valor=20, piso=5, teto=15)
        self.assertFalse(resultado["ok"], "Valor acima do teto deve ser rejeitado")
        self.assertIsNotNone(resultado["erro_codigo"], "Deve existir código de erro quando ok=False")
        self.assertEqual(resultado["piso"], 5)
        self.assertEqual(resultado["teto"], 15)

    def test_abaixo_do_piso(self):
        """Valor abaixo do piso deve resultar em ``ok`` False."""
        resultado = avaliar_encolhimento(valor=2, piso=5, teto=15)
        self.assertFalse(resultado["ok"], "Valor abaixo do piso deve ser rejeitado")
        self.assertIsNotNone(resultado["erro_codigo"], "Deve existir código de erro quando ok=False")
        self.assertEqual(resultado["piso"], 5)
        self.assertEqual(resultado["teto"], 15)

    def test_valor_invalido(self):
        """Passar um tipo não numérico deve levantar ``TypeError`` ou ``ValueError``."""
        with self.assertRaises((TypeError, ValueError)):
            avaliar_encolhimento(valor="texto", piso=5, teto=15)

if __name__ == "__main__":
    unittest.main()

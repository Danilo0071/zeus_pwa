import unittest
from agentes.zeus_cerca_encolhimento import avaliar_encolhimento

class TestZeusCercaEncolhimentoLimites(unittest.TestCase):
    def test_limites_aceitos(self):
        # Exemplo onde o valor está dentro dos limites
        result = avaliar_encolhimento(10, 5, 15)  # valor, piso, teto
        self.assertTrue(result.get('ok'))
        self.assertEqual(result.get('piso'), 5)
        self.assertEqual(result.get('teto'), 15)

    def test_limite_inferior(self):
        result = avaliar_encolhimento(3, 5, 15)
        self.assertFalse(result.get('ok'))
        self.assertIn('erro_codigo', result)

    def test_limite_superior(self):
        result = avaliar_encolhimento(20, 5, 15)
        self.assertFalse(result.get('ok'))
        self.assertIn('erro_codigo', result)

if __name__ == '__main__':
    unittest.main()

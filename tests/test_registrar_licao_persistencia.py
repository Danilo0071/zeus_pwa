import unittest
from agentes.registrar_licao_persistencia import registrar_licao_real

class TestRegistrarLicaoReal(unittest.TestCase):
    def test_registro_sucesso(self):
        resultado = registrar_licao_real("texto de teste", "unittest")
        self.assertIsInstance(resultado, dict)
        self.assertTrue(resultado.get("ok"))
        self.assertEqual(resultado.get("fonte"), "unittest")
        self.assertIsInstance(resultado.get("id"), str)
        self.assertTrue(len(resultado.get("id")) > 0)

if __name__ == "__main__":
    unittest.main()

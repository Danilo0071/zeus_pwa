# tests/test_zeus_fixo.py
import unittest
from agentes.zeus_fixo import aplicar_registro

class TestAplicarRegistro(unittest.TestCase):
    def test_atualiza_campos(self):
        registro = {
            "data": "2026-12-15",
            "origem": "unittest",
            "solucao": 42,
            "regra": "A"
        }
        resultado = {}
        aplicar_registro(registro, resultado)
        self.assertEqual(resultado, registro)

    def test_ignora_campos_extra(self):
        registro = {"data": "2026", "extra": "ignorar"}
        resultado = {}
        aplicar_registro(registro, resultado)
        self.assertEqual(resultado, {"data": "2026"})

if __name__ == "__main__":
    unittest.main()

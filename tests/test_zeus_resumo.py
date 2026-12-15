import unittest
from agentes.zeus_resumo import buscar_resumo

class TestZeusResumo(unittest.TestCase):
    def test_resumo_valido(self):
        item = {"texto": "Este é um texto de exemplo que tem mais de trinta caracteres."}
        self.assertTrue(buscar_resumo(item).startswith("Este é um texto de exemplo"))

    def test_resumo_vazio(self):
        self.assertEqual(buscar_resumo({"texto": ""}), "..")
        self.assertEqual(buscar_resumo({}), "..")
        self.assertEqual(buscar_resumo(None), "..")

if __name__ == "__main__":
    unittest.main()

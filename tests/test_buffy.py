import unittest
from agentes.buffy import aplicar_patch_tardio

class TestBuffy(unittest.TestCase):
    def test_aplicar_patch(self):
        pedido = {"id": 1}
        result = aplicar_patch_tardio(pedido)
        self.assertTrue(result.get("patch_tardio"))
        # original dict não deve ser modificado
        self.assertNotIn("patch_tardio", pedido)

if __name__ == "__main__":
    unittest.main()

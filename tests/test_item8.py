import unittest
from agentes.item8 import process_item8

class TestItem8(unittest.TestCase):
    def test_fonte_correta_envio_sucesso(self):
        data = {"source": "B2", "payload": 123}
        result = process_item8(data)
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["detail"], "enviado")

    def test_fonte_divergente(self):
        data = {"source": "R2", "payload": 456}
        result = process_item8(data)
        self.assertEqual(result["status"], "error")
        self.assertIn("fonte divergente", result["detail"].lower())

    def test_falha_antes_do_envio(self):
        data = {"source": "B2", "force_fail": True}
        result = process_item8(data)
        self.assertEqual(result["status"], "error")
        self.assertIn("falha simulada", result["detail"].lower())

if __name__ == "__main__":
    unittest.main()

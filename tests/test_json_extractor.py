import unittest
from agentes.json_extractor import _extrair_json_llm

class TestExtrairJsonLLM(unittest.TestCase):
    def test_valid_json(self):
        raw = "Aqui vai o resultado: {\"arquivos\": {\"caminho\": \"conteudo\"}, \"titulo\": \"ok\"}"
        data = _extrair_json_llm(raw)
        self.assertIn("arquivos", data)
        self.assertEqual(data["titulo"], "ok")

    def test_empty_response(self):
        with self.assertRaises(ValueError) as ctx:
            _extrair_json_llm("")
        self.assertIn("Resposta vazia", str(ctx.exception))

    def test_no_json(self):
        raw = "Não há JSON aqui, apenas texto."
        with self.assertRaises(ValueError) as ctx:
            _extrair_json_llm(raw)
        self.assertIn("Nenhum objeto JSON", str(ctx.exception))

    def test_malformed_json(self):
        raw = "Resultado: {\"arquivos\": [}"
        with self.assertRaises(ValueError) as ctx:
            _extrair_json_llm(raw)
        self.assertIn("Erro ao decodificar JSON", str(ctx.exception))

if __name__ == "__main__":
    unittest.main()

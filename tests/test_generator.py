import unittest
import json
from agentes.generator import gerar_resposta

class TestGerador(unittest.TestCase):
    def test_gerar_resposta_valida(self):
        titulo = "Teste"
        arquivos = {"agentes/generator.py": "conteúdo"}
        resultado = gerar_resposta(titulo, arquivos)
        # Deve ser JSON decodificável
        dados = json.loads(resultado)
        self.assertEqual(dados["titulo"], titulo)
        self.assertEqual(dados["arquivos"], arquivos)

if __name__ == "__main__":
    unittest.main()

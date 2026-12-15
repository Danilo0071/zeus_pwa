import unittest
from agentes.zeus_a import resumo_aprendizado

class TestResumoAprendizado(unittest.TestCase):
    def test_resumo_conteudo(self):
        texto = resumo_aprendizado()
        self.assertIsInstance(texto, str)
        self.assertTrue(len(texto) > 0)
        # Verifica se as três linhas esperadas estão presentes
        for trecho in [
            "PR #299 aprovado",
            "PR #303",
            "Revisão de fila",
        ]:
            self.assertIn(trecho, texto)

if __name__ == "__main__":
    unittest.main()

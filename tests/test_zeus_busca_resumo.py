import unittest
from agentes.zeus_busca_resumo import buscar_resumo

class TestBuscarResumo(unittest.TestCase):
    def test_vazio(self):
        self.assertEqual(buscar_resumo([]), "Sem fontes disponíveis")

    def test_sem_url(self):
        fontes = [
            {"titulo": "Artigo A", "trecho": "Fato A"},
            {"titulo": "Artigo B", "url": "http://exemplo.com/b", "trecho": "Fato B"}
        ]
        # Apenas a segunda tem URL válida
        esperado = "Fato B (http://exemplo.com/b)."
        self.assertEqual(buscar_resumo(fontes), esperado)

    def test_duplicada(self):
        fontes = [
            {"titulo": "Artigo X", "url": "http://exemplo.com/x", "trecho": "Fato X1"},
            {"titulo": "Artigo X", "url": "http://exemplo.com/x", "trecho": "Fato X2"},
            {"titulo": "Artigo Y", "url": "http://exemplo.com/y", "trecho": "Fato Y"}
        ]
        esperado = "Fato X1 (http://exemplo.com/x). Fato Y (http://exemplo.com/y)."
        self.assertEqual(buscar_resumo(fontes), esperado)

if __name__ == "__main__":
    unittest.main()

import unittest
from agentes.zeus_cerca_encolhimento_utils import (
    cortar_ordem,
    gerar_arquivo_completo,
    avaliar_encolhimento,
)

class TestZeusCercaEncUtils(unittest.TestCase):
    def test_cortar_ordem_no_limite(self):
        texto = "abc"
        self.assertEqual(cortar_ordem(texto, limite=10), "abc")

    def test_cortar_ordem_acima_limite(self):
        texto = "a" * 5
        esperado = "a" * 3 + "…"
        self.assertEqual(cortar_ordem(texto, limite=3), esperado)

    def test_gerar_arquivo_completo(self):
        conteudo = "conteúdo do arquivo"
        self.assertEqual(gerar_arquivo_completo(conteudo), conteudo)

    def test_avaliar_encolhimento_ok(self):
        dados = {"a": 1, "b": 2, "c": 3, "piso": 2, "teto": 5}
        resultado = avaliar_encolhimento(dados)
        self.assertTrue(resultado["ok"])
        self.assertEqual(resultado["erro_codigo"], 0)

    def test_avaliar_encolhimento_falha(self):
        dados = {"a": 1, "b": 2, "piso": 5, "teto": 10}
        resultado = avaliar_encolhimento(dados)
        self.assertFalse(resultado["ok"])
        self.assertEqual(resultado["erro_codigo"], 1)

if __name__ == "__main__":
    unittest.main()

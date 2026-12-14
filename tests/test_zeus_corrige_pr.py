import unittest
from agentes.zeus_corrige_pr import salvar_licao_verifica_pr, obter_licao_verifica_pr

class TestZeusCorrigePR(unittest.TestCase):
    def setUp(self):
        # Garante estado limpo antes de cada teste
        # Remove a lição se já existir
        lic = obter_licao_verifica_pr()
        if lic:
            # A função registrar_licao sobrescreve, então basta salvar outra vez com conteúdo vazio
            salvar_licao_verifica_pr()

    def test_salvar_e_obter_licao(self):
        salvar_licao_verifica_pr()
        lic = obter_licao_verifica_pr()
        self.assertIsNotNone(lic, "A lição deve ter sido salva")
        self.assertIn("descricao", lic)
        self.assertIn("data", lic)
        self.assertTrue(lic["descricao"].startswith("Antes de abrir PR novo"))

if __name__ == "__main__":
    unittest.main()

import unittest
from agentes.zeus_handler_persistencia import (
    handler_registrar_licao,
    formatar_prova,
    buscar_licao_por_id,
)

class TestRegistrarLicao(unittest.TestCase):
    def test_registro_e_recuperacao(self):
        texto = "Aprendi a usar o Zeus."
        fonte = "unittest"
        resultado = handler_registrar_licao(texto, fonte)
        self.assertTrue(resultado.get("ok"))
        self.assertIn("id", resultado)
        self.assertEqual(resultado["fonte"], fonte)

        # Verifica formatação da prova
        prova = formatar_prova(resultado)
        self.assertIn(resultado["id"], prova)

        # Recupera a lição pelo ID e verifica conteúdo
        licao = buscar_licao_por_id(resultado["id"])
        self.assertEqual(licao["texto"], texto)
        self.assertEqual(licao["fonte"], fonte)

if __name__ == "__main__":
    unittest.main()

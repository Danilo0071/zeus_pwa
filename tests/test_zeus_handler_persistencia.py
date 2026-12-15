import unittest
from agentes.zeus_handler_persistencia import registrar_licao

class TestRegistrarLicao(unittest.TestCase):
    def test_registro_sucesso(self):
        dados = {"id": 1, "conteudo": "exemplo", "autor": "zeus"}
        self.assertTrue(registrar_licao(dados))

    def test_falta_campo(self):
        dados = {"id": 1, "conteudo": "exemplo"}
        with self.assertRaises(ValueError):
            registrar_licao(dados)

    def test_tipo_incorreto(self):
        with self.assertRaises(TypeError):
            registrar_licao("não é dict")

if __name__ == "__main__":
    unittest.main()

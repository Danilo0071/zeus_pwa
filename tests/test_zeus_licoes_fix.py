'''tests/test_zeus_licoes_fix.py

Testes unitários para a função ``aplicar_registro`` definida em
``agentes/zeus_licoes_fix.py``.  Os testes cobrem:

* Atualização correta de chaves permitidas.
* Preservação de chaves não presentes no registro.
* Ignoração de valores ``None``.
* Não criação de chaves inesperadas.
''' 

import unittest
from agentes.zeus_licoes_fix import aplicar_registro

class TestAplicarRegistro(unittest.TestCase):
    def test_atualiza_chaves_permitidas(self):
        estado = {"resultado": "ok", "data": "2023-01-01"}
        registro = {"resultado": "falha", "solucao": "retry"}
        esperado = {"resultado": "falha", "data": "2023-01-01", "solucao": "retry"}
        self.assertEqual(aplicar_registro(registro, estado), esperado)

    def test_preserva_chaves_ausentes(self):
        estado = {"resultado": "ok", "origem": "api"}
        registro = {"data": "2024-05-10"}
        esperado = {"resultado": "ok", "origem": "api", "data": "2024-05-10"}
        self.assertEqual(aplicar_registro(registro, estado), esperado)

    def test_ignora_valores_none(self):
        estado = {"resultado": "ok", "regra": "antiga"}
        registro = {"resultado": None, "regra": "nova"}
        esperado = {"resultado": "ok", "regra": "nova"}
        self.assertEqual(aplicar_registro(registro, estado), esperado)

    def test_nao_adiciona_chaves_invalidas(self):
        estado = {"resultado": "ok"}
        registro = {"invalid": "valor", "data": "2022-12-31"}
        esperado = {"resultado": "ok", "data": "2022-12-31"}
        self.assertEqual(aplicar_registro(registro, estado), esperado)

if __name__ == "__main__":
    unittest.main()

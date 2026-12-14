# -*- coding: utf-8 -*-
"""tests/test_zeus_registra_licao.py

Testes unitários para ``agentes/zeus_registra_licao.py``.
Utiliza ``unittest.mock`` para substituir os adaptadores e as funções de
domínio, garantindo que o fluxo de registro e verificação seja exercitado
sem dependências externas.
"""

import unittest
from unittest.mock import MagicMock, patch

# O módulo a ser testado.
from agentes import zeus_registra_licao


class TestRegistrarELerLicao(unittest.TestCase):
    @patch("agentes.zeus_registra_licao.consultar_licao_por_id")
    @patch("agentes.zeus_registra_licao.registrar_licao_com_prova")
    def test_registrar_e_verificar_ok(self, mock_registrar, mock_consultar):
        # Simula o retorno da função de registro.
        mock_registrar.return_value = {
            "id": "abc123",
            "texto": "Persistência falha ao salvar lições",
        }
        # Simula a consulta retornando exatamente o mesmo texto.
        mock_consultar.return_value = {
            "id": "abc123",
            "texto": "Persistência falha ao salvar lições",
        }

        resultado = zeus_registra_licao.registrar_e_verificar()
        self.assertEqual(resultado["status"], "ok")
        self.assertEqual(resultado["fonte"], "Muse")
        self.assertEqual(resultado["id"], "abc123")

    @patch("agentes.zeus_registra_licao.consultar_licao_por_id")
    @patch("agentes.zeus_registra_licao.registrar_licao_com_prova")
    def test_registrar_e_verificar_erro(self, mock_registrar, mock_consultar):
        mock_registrar.return_value = {
            "id": "def456",
            "texto": "Texto original",
        }
        # Consulta devolve texto diferente → erro.
        mock_consultar.return_value = {
            "id": "def456",
            "texto": "Texto alterado",
        }

        resultado = zeus_registra_licao.registrar_e_verificar()
        self.assertEqual(resultado["status"], "erro")
        self.assertEqual(resultado["id"], "def456")


if __name__ == "__main__":
    unittest.main()

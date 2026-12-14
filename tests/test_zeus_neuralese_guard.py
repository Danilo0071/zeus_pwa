# tests/test_zeus_neuralese_guard.py
"""Testes para o guard zeus_neuralese_guard."""

import unittest

from agentes.zeus_neuralese_guard import (
    registrar_e_verificar,
    validar_handler,
)

class TestZeusNeuraleseGuard(unittest.TestCase):
    def test_registrar_e_verificar(self):
        id_licao = "LC-20261214-214905-F822"
        conteudo = "Esta é a lição de teste."
        sucesso = registrar_e_verificar(id_licao, conteudo)
        self.assertTrue(sucesso, "A lição deve ser registrada e lida corretamente")

    def test_handler_integridade(self):
        """Garante que as funções essenciais ainda existam no módulo principal."""
        status = validar_handler()
        for nome, presente in status.items():
            self.assertTrue(
                presente,
                f"A função {nome} deve estar presente no módulo principal",
            )

if __name__ == "__main__":
    unittest.main()

import unittest
from typing import Dict, List

# Importa as funções a serem testadas
from agentes.zeus_licoes import registrar_licao, consultar_licoes

class MockB2:
    """Mock simples que simula as funções b2_get e b2_put usando um dicionário em memória."""

    def __init__(self):
        self._store: Dict[str, List[Dict[str, str]]] = {}

    def get(self, chave: str):
        return self._store.get(chave)

    def put(self, chave: str, valor):
        self._store[chave] = valor

class TestZeusLicoes(unittest.TestCase):
    def setUp(self):
        self.mock = MockB2()

    def test_registrar_e_consultar(self):
        # Primeiro registro
        ok = registrar_licao(
            b2_get=self.mock.get,
            b2_put=self.mock.put,
            problema="Falha de sintaxe",
            causa_raiz="Caractere de continuação indevido",
            solucao_aplicada="Remover barra invertida extra",
        )
        self.assertTrue(ok)

        # Segundo registro
        registrar_licao(
            b2_get=self.mock.get,
            b2_put=self.mock.put,
            problema="Erro de import",
            causa_raiz="Módulo inexistente",
            solucao_aplicada="Corrigir nome do módulo",
        )

        # Consulta
        licoes = consultar_licoes(self.mock.get)
        self.assertEqual(len(licoes), 2)
        self.assertEqual(licoes[0]["problema"], "Falha de sintaxe")
        self.assertEqual(licoes[1]["causa_raiz"], "Módulo inexistente")

if __name__ == "__main__":
    unittest.main()

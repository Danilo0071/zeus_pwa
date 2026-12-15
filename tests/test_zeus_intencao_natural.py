'''tests/test_zeus_intencao_natural.py

Testes unitários para o módulo ``agentes.zeus_intencao_natural``.
Usa a biblioteca padrão ``unittest``.
''' 

import unittest
from agentes.zeus_intencao_natural import parse_intent

class TestZeusIntencaoNatural(unittest.TestCase):
    def test_intent_compra(self):
        result = parse_intent('Eu gostaria de comprar um livro')
        self.assertEqual(result['intent'], 'compra')
        self.assertGreaterEqual(result['confidence'], 0.3)

    def test_intent_venda(self):
        result = parse_intent('Preciso vender meu carro')
        self.assertEqual(result['intent'], 'venda')
        self.assertGreaterEqual(result['confidence'], 0.3)

    def test_intent_consulta(self):
        result = parse_intent('Pode me ajudar a buscar informações?')
        self.assertEqual(result['intent'], 'consulta')
        self.assertGreaterEqual(result['confidence'], 0.3)

    def test_intent_desconhecido(self):
        result = parse_intent('Esta frase não contém palavras‑chave')
        self.assertEqual(result['intent'], 'desconhecido')
        self.assertEqual(result['confidence'], 0.0)

    def test_vazio(self):
        result = parse_intent('   ')
        self.assertEqual(result['intent'], 'desconhecido')
        self.assertEqual(result['confidence'], 0.0)

if __name__ == '__main__':
    unittest.main()

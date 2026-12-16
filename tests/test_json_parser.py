import unittest
from agentes.json_parser import parse_response

class TestJsonParser(unittest.TestCase):
    def test_valid_json(self):
        txt = '{"titulo":"Teste","arquivos":{"a.txt":"conteudo"}}'
        result = parse_response(txt)
        self.assertIn('titulo', result)
        self.assertEqual(result['titulo'], 'Teste')

    def test_empty_response(self):
        result = parse_response('')
        self.assertEqual(result['error'], 'empty_response')

    def test_invalid_json(self):
        txt = '{titulo:Teste}'
        result = parse_response(txt)
        self.assertEqual(result['error'], 'json_decode')
        self.assertIn('Expecting', result['message'])

if __name__ == '__main__':
    unittest.main()

import unittest
from agentes.codificador import codificar_licao

class TestCodificador(unittest.TestCase):
    def test_codifica_valido(self):
        s = codificar_licao('erro1', 'causa|test', 'regra\\x', 'prova')
        # esperado: erro1|causa\|test|regra\\x|prova
        self.assertEqual(s, 'erro1|causa\\|test|regra\\\\x|prova')

    def test_campos_vazios(self):
        with self.assertRaises(ValueError):
            codificar_licao('', 'c', 'r', 'p')
        with self.assertRaises(ValueError):
            codificar_licao('e', '', 'r', 'p')
        with self.assertRaises(ValueError):
            codificar_licao('e', 'c', '', 'p')
        with self.assertRaises(ValueError):
            codificar_licao('e', 'c', 'r', '')

    def test_escapando_pipe_e_backslash(self):
        s = codificar_licao('e|r', 'c\\', 'r', 'p')
        self.assertEqual(s, 'e\\|r|c\\\\|r|p')

if __name__ == '__main__':
    unittest.main()

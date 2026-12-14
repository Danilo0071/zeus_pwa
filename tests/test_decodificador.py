import unittest
from agentes.decodificador import decodificar_licao

class TestDecodificador(unittest.TestCase):
    def test_decodifica_valido(self):
        texto = 'erro1|causa\\|test|regra\\\\x|prova'
        d = decodificar_licao(texto)
        esperado = {
            'erro': 'erro1',
            'causa': 'causa|test',
            'regra': 'regra\\x',
            'prova': 'prova',
        }
        self.assertEqual(d, esperado)

    def test_escape_desconhecido(self):
        with self.assertRaises(ValueError):
            decodificar_licao('erro|causa\\x|regra|prova')

    def test_escape_incompleto(self):
        with self.assertRaises(ValueError):
            decodificar_licao('erro|causa|regra|prova\\')

    def test_numero_de_campos_incorreto(self):
        with self.assertRaises(ValueError):
            decodificar_licao('apenas|dois|campos')

    def test_campo_vazio(self):
        # campo 'causa' fica vazio após des‑escapagem
        with self.assertRaises(ValueError):
            decodificar_licao('erro||regra|prova')

    def test_roundtrip_com_acento(self):
        original = ('erró', 'cáusa com á', 'régra', 'próva')
        from agentes.codificador import codificar_licao
        cod = codificar_licao(*original)
        dec = decodificar_licao(cod)
        self.assertEqual(dec, {
            'erro': original[0],
            'causa': original[1],
            'regra': original[2],
            'prova': original[3],
        })

if __name__ == '__main__':
    unittest.main()

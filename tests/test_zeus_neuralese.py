import unittest
from agentes.zeus_neuralese import codificar_licao, decodificar_licao

class TestZeusNeuralese(unittest.TestCase):
    def test_round_trip(self):
        erro = 'Erro de conexão'
        causa = 'Timeout inesperado'
        regra = 'Rever timeout'
        prova = 'OK'
        cod = codificar_licao(erro, causa, regra, prova)
        dec = decodificar_licao(cod)
        self.assertEqual(dec, {'erro': erro, 'causa': causa, 'regra': regra, 'prova': prova})

    def test_accentos(self):
        erro = 'Falha ao salvar – ícone'
        causa = 'Permissão negada – usuário'
        regra = 'Verificar chmod'
        prova = 'Sucesso ✅'
        cod = codificar_licao(erro, causa, regra, prova)
        self.assertIn('í', cod)  # garante que acentos permanecem
        dec = decodificar_licao(cod)
        self.assertEqual(dec['erro'], erro)
        self.assertEqual(dec['prova'], prova)

    def test_separador_no_texto(self):
        erro = 'Erro|com|pipe'
        causa = 'Causa|com|pipe'
        regra = 'Regra|com|pipe'
        prova = 'Prova|com|pipe'
        cod = codificar_licao(erro, causa, regra, prova)
        # o pipe interno deve estar escapado
        self.assertNotIn('|', cod.split('|')[0])
        dec = decodificar_licao(cod)
        self.assertEqual(dec['erro'], erro)
        self.assertEqual(dec['prova'], prova)

    def test_campo_vazio(self):
        with self.assertRaises(ValueError) as cm:
            codificar_licao('', 'c', 'r', 'p')
        # codificar não valida, mas decodificar deve falhar
        cod = codificar_licao('', 'c', 'r', 'p')
        with self.assertRaises(ValueError) as cm2:
            decodificar_licao(cod)
        self.assertIn('erro', str(cm2.exception))

    def test_prova_ausente(self):
        # texto com apenas 3 campos
        texto = 'e|c|r'
        with self.assertRaises(ValueError) as cm:
            decodificar_licao(texto)
        self.assertIn('número inesperado de campos', str(cm.exception))

    def test_texto_corrompido(self):
        # escape incompleto
        texto = 'e\\|c|r|p'
        with self.assertRaises(ValueError):
            decodificar_licao(texto)

if __name__ == '__main__':
    unittest.main()

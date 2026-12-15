import unittest
from agentes.zeus_aprendizado_resumo import resumo_aprendizado

class TestResumoAprendizado(unittest.TestCase):
    def test_aprendida(self):
        lic = [{
            'texto': 'Teste de prova',
            'ok': True,
            'fonte': 'Muse',
            'id': 'LC-123'
        }]
        out = resumo_aprendizado(lic)
        self.assertIn('Lições aprendidas:', out)
        self.assertIn('Teste de prova', out)
        self.assertIn('fonte: Muse', out)
        self.assertIn('id: LC-123', out)
        self.assertNotIn('pendente', out)

    def test_pendente(self):
        lic = [{
            'texto': 'Sem prova',
            'ok': False,
            'fonte': '',
            'id': ''
        }]
        out = resumo_aprendizado(lic)
        self.assertIn('Lições pendentes:', out)
        self.assertIn('Sem prova', out)
        self.assertIn('pendente', out)
        self.assertNotIn('Lições aprendidas:', out)

    def test_vazio(self):
        self.assertEqual(resumo_aprendizado([]), 'Ainda não há lição provada.')

    def test_item_invalido(self):
        lic = ['string inválida', {'texto': 'Ok', 'ok': True, 'fonte': 'F', 'id': 'I'}]
        out = resumo_aprendizado(lic)
        # O item inválido deve ser tratado como pendente, mas não gerar exceção
        self.assertIn('Lições pendentes:', out)
        self.assertIn('Item inválido', out)
        self.assertIn('Ok', out)
        self.assertIn('Lições aprendidas:', out)

if __name__ == '__main__':
    unittest.main()

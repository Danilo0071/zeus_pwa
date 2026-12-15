import unittest
from agentes.zeus_intencao_natural import process_intent

class TestIntencaoNatural(unittest.TestCase):
    def test_anota_ai_com_acento(self):
        # "Anotá aí" tem acento, deve ser normalizado e reconhecido
        res = process_intent("Anotá aí, por favor")
        self.assertEqual(res["intent"], "anotar")
        self.assertGreaterEqual(res["confidence"], 0.8)

    def test_anota_ai_sem_acento(self):
        res = process_intent("Anota ai agora")
        self.assertEqual(res["intent"], "anotar")
        self.assertAlmostEqual(res["confidence"], 0.9)

    def test_conversa_generica_conf_baixa(self):
        res = process_intent("Oi, tudo bem?")
        self.assertEqual(res["intent"], "conversa")
        self.assertLess(res["confidence"], 0.5)

    def test_conversa_outra_frase(self):
        res = process_intent("Qual é a previsão do tempo?")
        self.assertEqual(res["intent"], "conversa")
        self.assertAlmostEqual(res["confidence"], 0.3)

    def test_normalizacao_remove_acentos(self):
        # Verifica que a normalização realmente remove acentos
        from agentes.zeus_intencao_natural import _normalize
        self.assertEqual(_normalize("Anotá aí"), "anota ai")

    def test_confidence_valor_esperado(self):
        # Garante que a confiança para conversa genérica é exatamente 0.3
        self.assertEqual(process_intent("Olá")["confidence"], 0.3)

if __name__ == '__main__':
    unittest.main()

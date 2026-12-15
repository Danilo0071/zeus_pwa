import unittest
from agentes.zeus_intencao_natural import detectar_intencao

class TestDeteccaoIntencaoNatural(unittest.TestCase):
    def test_guardar_memoria(self):
        frases = [
            "Guarda isso pra mim, por favor",
            "Anota aí o número 12345"
        ]
        for f in frases:
            res = detectar_intencao(f)
            self.assertEqual(res["intencao"], "guardar_memoria")
            self.assertGreaterEqual(res["confianca"], 0.8)

    def test_lembrar(self):
        frases = [
            "Lembra do que eu te pedi ontem?",
            "Recorda a lista de compras"
        ]
        for f in frases:
            res = detectar_intencao(f)
            self.assertEqual(res["intencao"], "lembrar")
            self.assertGreaterEqual(res["confianca"], 0.8)

    def test_o_que_aprendeu(self):
        frases = [
            "O que você aprendeu hoje?",
            "Mostra suas lições recentes"
        ]
        for f in frases:
            res = detectar_intencao(f)
            self.assertEqual(res["intencao"], "o_que_aprendeu")
            self.assertGreaterEqual(res["confianca"], 0.8)

    def test_status(self):
        frases = [
            "Qual o status do projeto?",
            "Como está a situação atual?"
        ]
        for f in frases:
            res = detectar_intencao(f)
            self.assertEqual(res["intencao"], "status")
            self.assertGreaterEqual(res["confianca"], 0.8)

    def test_conversa_vazia(self):
        res = detectar_intencao("")
        self.assertEqual(res["intencao"], "conversa")
        self.assertLess(res["confianca"], 0.5)

    def test_conversa_comum(self):
        frases = [
            "Oi, tudo bem?",
            "Como vai você?"
        ]
        for f in frases:
            res = detectar_intencao(f)
            self.assertEqual(res["intencao"], "conversa")
            self.assertLess(res["confianca"], 0.5)

if __name__ == "__main__":
    unittest.main()

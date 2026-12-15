import unittest

from agentes.zeus_intencao_natural import detectar_intencao


class TestIntencaoNatural(unittest.TestCase):
    def checar(self, frases, esperado):
        for frase in frases:
            with self.subTest(frase=frase):
                resultado = detectar_intencao(frase)
                self.assertEqual(resultado["intencao"], esperado)
                self.assertGreater(resultado["confianca"], 0.5)

    def test_guardar_memoria_variacoes_e_acentos(self):
        self.checar(["Anota aí", "Anota ai", "Guarda isso pra mim", "Não esquece esse fato"], "guardar_memoria")

    def test_lembrar_variacoes(self):
        self.checar(["Me lembra de ligar", "Lembre-me do prazo"], "lembrar")

    def test_consulta_aprendizado_variacoes(self):
        self.checar(["O que você aprendeu hoje?", "Me mostra suas lições"], "o_que_aprendeu")

    def test_status_variacoes(self):
        self.checar(["Qual é o status?", "Como está o projeto?"], "status")

    def test_vazio_conversa_comum_e_entrada_invalida(self):
        for texto in ("", "   ", "Oi, tudo bem?", "Qual o clima?", None, 42, {}):
            with self.subTest(texto=texto):
                resultado = detectar_intencao(texto)
                self.assertEqual(resultado, {"intencao": "conversa", "confianca": 0.3})

    def test_repeticao_retorna_uma_intencao_estavel(self):
        frase = "Anota aí, anota aí"
        esperado = {"intencao": "guardar_memoria", "confianca": 0.9}
        self.assertEqual(detectar_intencao(frase), esperado)
        self.assertEqual(detectar_intencao(frase), esperado)
        self.assertEqual(len(detectar_intencao(frase)), 2)


if __name__ == "__main__":
    unittest.main()

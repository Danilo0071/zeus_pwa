import unittest

from agentes.zeus_intencao_natural import _normalize, detectar_intencao, process_intent


class TestIntencaoNatural(unittest.TestCase):
    def checar(self, frases, esperado):
        for frase in frases:
            with self.subTest(frase=frase):
                resultado = detectar_intencao(frase)
                self.assertEqual(resultado["intencao"], esperado)
                self.assertGreater(resultado["confianca"], 0.5)
                self.assertTrue(resultado[esperado])
                self.assertEqual(sum(resultado[k] for k in ("guardar_memoria", "lembrar",
                                 "o_que_aprendeu", "status", "conversa")), 1)

    def test_guardar_memoria_variacoes_e_acentos(self):
        self.checar(["Anota aí", "Guarda isso pra mim", "Não esquece esse fato",
                     "Anota aí o número 12345"], "guardar_memoria")

    def test_lembrar_variacoes(self):
        self.checar(["Me lembra de ligar", "Lembre-me do prazo",
                     "Lembra do que eu te pedi ontem?", "Recorda a lista"], "lembrar")

    def test_consulta_aprendizado_variacoes(self):
        self.checar(["O que você aprendeu hoje?", "Me mostra suas lições",
                     "Ensina", "Mostra suas lições recentes"], "o_que_aprendeu")

    def test_status_variacoes(self):
        self.checar(["Qual é o status?", "Como está o projeto?",
                     "Como está a situação atual?"], "status")

    def test_vazio_conversa_comum_e_entrada_invalida(self):
        for texto in ("", "   ", "Oi, tudo bem?", "Como vai?", "Qual o clima?", None, 42, {}):
            with self.subTest(texto=texto):
                resultado = detectar_intencao(texto)
                self.assertEqual(resultado["intencao"], "conversa")
                self.assertEqual(resultado["confianca"], 0.3)

    def test_repeticao_retorna_uma_intencao_estavel(self):
        frase = "Anota aí, anota aí"
        esperado = detectar_intencao(frase)
        self.assertEqual(esperado["intencao"], "guardar_memoria")
        self.assertEqual(sum(esperado[k] for k in ("guardar_memoria", "lembrar",
                         "o_que_aprendeu", "status", "conversa")), 1)
        self.assertEqual(detectar_intencao(frase), esperado)


class TestCompatibilidadePR315(unittest.TestCase):
    def test_anota_ai_com_acento(self):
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
        self.assertEqual(_normalize("Anotá aí"), "anota ai")

    def test_confidence_valor_esperado(self):
        self.assertEqual(process_intent("Olá")["confidence"], 0.3)


if __name__ == "__main__":
    unittest.main()

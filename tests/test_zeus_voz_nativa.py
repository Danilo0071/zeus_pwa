import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "agentes"))
from zeus_voz_nativa import (VOZ_UNICA, dividir_frases, eventos_frases,
                             fim_de_fala, linha_ndjson)


class FrasesTest(unittest.TestCase):
    def test_primeira_curta_e_streaming(self):
        texto = ("A temperatura em Ipatinga agora e 30 graus, ceu limpo. "
                 "Amanha sobe para 33, com pancada de chuva no fim da tarde. "
                 "Quer que eu avise se mudar?")
        frases = dividir_frases(texto)
        self.assertGreaterEqual(len(frases), 2)
        self.assertLessEqual(len(frases[0]), 75)
        self.assertEqual(" ".join(frases), texto)

    def test_decimal_e_abreviatura_nao_quebram(self):
        frases = dividir_frases("12,5% de 80 e 10. O Dr. Silva confirmou 1.5 vez.")
        self.assertTrue(any("12,5%" in f and "10" in f for f in frases))
        self.assertTrue(any("Dr. Silva" in f for f in frases))

    def test_vazio(self):
        self.assertEqual(dividir_frases(""), [])
        self.assertEqual(dividir_frases(None), [])


class EventosTest(unittest.TestCase):
    def test_eventos_frase_fim_voz_unica(self):
        evs = list(eventos_frases({"resposta": "Pronto, Danilo, terminei aqui. Trade armado na zona.",
                                   "interaction_id": "x1"}))
        self.assertEqual([e["tipo"] for e in evs], ["frase", "frase", "fim"])
        self.assertEqual(evs[0]["voz"], VOZ_UNICA)
        self.assertTrue(evs[1]["ultima"])
        self.assertEqual(evs[-1]["interaction_id"], "x1")
        for e in evs:
            self.assertEqual(json.loads(linha_ndjson(e)), e)


class FimDeFalaTest(unittest.TestCase):
    def test_regras(self):
        self.assertFalse(fim_de_fala("", 5000))
        self.assertTrue(fim_de_fala("oi", 0, final=True))
        self.assertTrue(fim_de_fala("temperatura de Ipatinga agora", 900))
        self.assertFalse(fim_de_fala("temperatura de Ipatinga agora", 500))
        self.assertFalse(fim_de_fala("e ai", 900))   # curta espera mais
        self.assertTrue(fim_de_fala("e ai", 1400))


if __name__ == "__main__":
    unittest.main()

"""Vocativo do Zeus depois de ":" ou ";" conta como chamada (16/12).

Falha real: a Buffy postou na #157 "Rodada 11, teste do caminho certo:
Zeus, proponha UM arquivo so..." e o Zeus nao deu ack por ~30 min. O
vocativo estava no meio do paragrafo, logo apos dois-pontos, e o
_ZEUS_VOCATIVO so aceitava inicio de linha ou depois de . ! ?.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from agentes import zeus_agente_equipe as z  # noqa: E402


class TestVocativoDoisPontos(unittest.TestCase):
    def test_vocativo_apos_dois_pontos_e_chamada(self):
        corpo = ("**Buffy:** rodada 10 rodou, mas veio sem a linha.\n\n"
                 "Rodada 11, teste do caminho certo: Zeus, proponha UM "
                 "arquivo so, caminho `prova_item6_r11.txt` na raiz.")
        self.assertTrue(z.enderecado_ao_zeus(corpo))

    def test_vocativo_apos_ponto_e_virgula_e_chamada(self):
        corpo = "**Muse:** segue o estado; Zeus, confirme o PR 403."
        self.assertTrue(z.enderecado_ao_zeus(corpo))

    def test_vocativo_no_inicio_continua_valendo(self):
        corpo = "**Buffy:** ok.\n\nZeus, proponha um arquivo."
        self.assertTrue(z.enderecado_ao_zeus(corpo))

    def test_comentario_sem_vocativo_nao_e_chamada(self):
        corpo = ("**Buffy:** item 6 sem X; citei o Zeus no texto mas o "
                 "pedido e da Toqi.")
        self.assertFalse(z.enderecado_ao_zeus(corpo))


if __name__ == "__main__":
    unittest.main()

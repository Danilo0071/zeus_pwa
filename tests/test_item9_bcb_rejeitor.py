"""Item 9: rejeitor noticia velha/projecao (sonda Toqi 16/12).

Falso positivo Selic: noticia antiga com "hoje" da data dela e
projecao Focus com percentual semantico passavam como valor atual.
Fonte oficial conferida na sonda: BCB SGS serie 432 (meta Selic),
16/12/2026 = 13,75% a.a. Valor vigente passa; velha/projecao nao.
"""
import os
import sys
import unittest
from datetime import date

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from agentes import zeus_pesquisa_fonte as p  # noqa: E402

HOJE = date(2026, 12, 16)


class TestRejeitorVelhaProjecao(unittest.TestCase):
    def test_noticia_velha_com_hoje_rejeita(self):
        trecho = ("Publicado em 09/12/2025. Copom mantem hoje a taxa "
                  "Selic em 15,00% ao ano.")
        motivo = p._motivo_sem_atualidade(trecho, hoje=HOJE)
        self.assertIn("noticia velha", motivo)

    def test_noticia_velha_data_extenso_no_corpo_rejeita(self):
        trecho = "Hoje a Selic esta em 15,00% ao ano, decidiu o Copom."
        corpo = ("Publicado em 10 de dezembro de 2025. " + trecho)
        motivo = p._motivo_sem_atualidade(
            trecho, texto_pagina=corpo, hoje=HOJE)
        self.assertIn("noticia velha", motivo)

    def test_projecao_focus_ano_futuro_rejeita(self):
        trecho = ("Projecao do Focus: a Selic deve encerrar 2027 em "
                  "12,00% ao ano, segundo a expectativa do mercado.")
        motivo = p._motivo_sem_atualidade(trecho, hoje=HOJE)
        self.assertIn("projecao", motivo)

    def test_previsao_sem_ano_com_verbo_rejeita(self):
        trecho = ("A previsao e de que a taxa Selic deve cair para "
                  "12,50% nas proximas reunioes do Copom.")
        motivo = p._motivo_sem_atualidade(trecho, hoje=HOJE)
        self.assertIn("projecao", motivo)

    def test_valor_vigente_bcb_passa(self):
        trecho = ("A meta da taxa Selic vigente e de 13,75% ao ano, "
                  "definida pelo Copom em 09/12/2026.")
        self.assertIsNone(p._motivo_sem_atualidade(trecho, hoje=HOJE))

    def test_noticia_recente_com_hoje_passa(self):
        trecho = ("Publicado em 10/12/2026. Copom mantem hoje a taxa "
                  "Selic em 13,75% ao ano.")
        self.assertIsNone(p._motivo_sem_atualidade(trecho, hoje=HOJE))

    def test_vigente_com_projecao_longe_passa(self):
        trecho = ("A taxa Selic vigente hoje e 13,75% ao ano. "
                  "A projecao de inflacao do relatorio segue no centro "
                  "da meta no horizonte relevante do Copom.")
        self.assertIsNone(p._motivo_sem_atualidade(trecho, hoje=HOJE))

    def test_trecho_valor_atual_pagina_velha_sem_trecho(self):
        texto = ("Publicado em 09/12/2025. Hoje a Selic esta em "
                 "15,00% ao ano, decidiu o Copom na reuniao.")
        self.assertIsNone(
            p.trecho_valor_atual(texto, ["taxa", "selic", "hoje"]))

    def test_trecho_valor_atual_vigente_acha(self):
        texto = ("A meta da taxa Selic vigente e de 13,75% ao ano, "
                 "definida pelo Copom em 09/12/2026.")
        trecho = p.trecho_valor_atual(texto, ["taxa", "selic", "hoje"])
        self.assertIsNotNone(trecho)
        self.assertIn("13,75%", trecho[0])


if __name__ == "__main__":
    unittest.main()

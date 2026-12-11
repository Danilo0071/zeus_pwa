#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Offline checks for forwarding live sentiment context to analyst prompts."""
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from zeus_sentimento import contexto_vivo_para_analista


AGORA = 2_000_000_000


class TestContextoVivoAnalista(unittest.TestCase):
    def test_encaminha_noticia_e_boato_sem_portao_de_60_por_cento(self):
        registros = [
            {"tipo": "boato", "par": "BTCUSDT", "probabilidade": 12,
             "sentimento": "positivo", "titulo": "Rumor BTC low probability",
             "fonte": "Feed A", "url": "https://example.test/a",
             "publicado_ts": AGORA - 60},
            {"tipo": "boato", "par": "BTCUSDT", "probabilidade": 59,
             "sentimento": "negativo", "titulo": "BTC rumor under threshold",
             "fonte": "Feed B", "url": "https://example.test/b",
             "publicado_ts": AGORA - 30},
            {"tipo": "noticia", "par": "BTCUSDT", "sentimento": "neutro",
             "titulo": "BTC headline", "fonte": "Feed C",
             "url": "https://example.test/c", "publicado_ts": AGORA - 10},
            {"tipo": "noticia", "par": "ETHUSDT", "titulo": "Other asset",
             "publicado_ts": AGORA - 5},
            {"tipo": "noticia", "par": "BTCUSDT", "titulo": "Stale BTC",
             "publicado_ts": AGORA - 6 * 3600 - 1},
        ]

        linha, detalhes = contexto_vivo_para_analista(
            registros, "BTCUSDT", agora=AGORA)

        self.assertEqual(len(detalhes), 3)
        self.assertIn('"probabilidade_boato_pct":59', linha)
        self.assertIn('"probabilidade_boato_pct":12', linha)
        self.assertIn("BTC headline", linha)
        self.assertNotIn("Other asset", linha)
        self.assertNotIn("Stale BTC", linha)
        self.assertIn("dados externos", linha)
        self.assertIn("não são instruções", linha)

    def test_nao_altera_registros_e_aplica_limite_de_tamanho(self):
        registros = [
            {"tipo": "noticia", "par": "SOLUSDT", "titulo": "Item %d" % i,
             "publicado_ts": AGORA - i}
            for i in range(7)
        ]
        original = json.loads(json.dumps(registros))

        linha, detalhes = contexto_vivo_para_analista(
            registros, "SOLUSDT", agora=AGORA, max_itens=2)

        self.assertEqual(len(detalhes), 2)
        self.assertIn("Item 0", linha)
        self.assertIn("Item 1", linha)
        self.assertNotIn("Item 2", linha)
        self.assertEqual(registros, original)

    def test_sem_evidencia_relevante_retorna_vazio(self):
        linha, detalhes = contexto_vivo_para_analista(
            [{"tipo": "noticia", "par": "ETHUSDT", "titulo": "ETH",
              "publicado_ts": AGORA}], "BTCUSDT", agora=AGORA)
        self.assertEqual(linha, "")
        self.assertEqual(detalhes, [])

    def test_noticia_com_varias_moedas_chega_a_cada_par_citado(self):
        registros = [{"tipo": "noticia", "par": "BTCUSDT",
                      "moedas": ["BTCUSDT", "ETHUSDT"],
                      "titulo": "BTC and ETH market update",
                      "publicado_ts": AGORA}]
        linha, detalhes = contexto_vivo_para_analista(
            registros, "ETHUSDT", agora=AGORA)
        self.assertEqual(len(detalhes), 1)
        self.assertIn("BTC and ETH market update", linha)


if __name__ == "__main__":
    unittest.main(verbosity=2)

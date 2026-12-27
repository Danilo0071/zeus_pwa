# -*- coding: utf-8 -*-
"""v88f: prazo do pedido da voz alinhado entre cliente e servidor.

Toqi (26/12, #157 8089626884): o cliente parava de pollar aos 12s e
mandava repetir, mas o servidor mantinha o pedido por ate 60s e
concluia uma resposta que ninguem ia ler. Agora o poll segue ate um teto
de 30s (cadeia documentada: LLM 6s x2 + reflexao 6s + busca 6s = 24s),
com aviso visivel depois dos 12s, e no teto o cliente descarta o pedido
no servidor. Descartado = conclusao tardia nao entra mais.
"""
import re
import sys
import unittest
from pathlib import Path

R = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(R / "agentes"))

import zeus_app_servidor as srv  # noqa: E402

JS = (R / "zeus-app-fix.js").read_text(encoding="utf-8")


class TestDescartarNoServidor(unittest.TestCase):
    def setUp(self):
        srv._PEDIDOS.clear()

    def tearDown(self):
        srv._PEDIDOS.clear()

    def test_descartar_fecha_o_pedido(self):
        pid = srv._pedido_novo(owner="tokA", conversa_id="conv1")
        self.assertEqual(srv.pedido_descartar(pid, "tokA", "conv1")[0],
                         "descartado")
        self.assertEqual(srv.pedido_status(pid, "tokA", "conv1"),
                         ("discarded", None))
        self.assertIsNone(srv.pedido_pronto(pid, "tokA"))

    def test_conclusao_tardia_nao_entra_depois_do_descarte(self):
        pid = srv._pedido_novo(owner="tokA", conversa_id="conv1")
        srv.pedido_descartar(pid, "tokA", "conv1")
        srv._pedido_concluir(pid, {"resposta": "tarde demais"})
        self.assertEqual(srv.pedido_status(pid, "tokA", "conv1"),
                         ("discarded", None))

    def test_outro_dono_ou_outro_turno_nao_descarta(self):
        pid = srv._pedido_novo(owner="tokA", conversa_id="conv1")
        self.assertEqual(srv.pedido_descartar(pid, "tokB", "conv1")[0],
                         "unknown")
        self.assertEqual(srv.pedido_descartar(pid, "tokA", "conv2")[0],
                         "unknown")
        self.assertEqual(srv.pedido_descartar(pid, "tokA", "")[0], "unknown")
        self.assertEqual(srv.pedido_status(pid, "tokA", "conv1"),
                         ("pending", None))

    def test_descartado_nao_vira_completo_ao_pollar(self):
        pid = srv._pedido_novo(owner="tokA", conversa_id="conv1")
        srv.pedido_descartar(pid, "tokA", "conv1")
        srv._pedido_concluir(pid, {"resposta": "oi"})
        self.assertEqual(srv.pedido_status(pid, "tokB", "conv1"),
                         ("unknown", None))

    def test_descartado_some_depois_da_carencia(self):
        pid = srv._pedido_novo(owner="tokA")
        srv.pedido_descartar(pid, "tokA")
        srv._PEDIDOS[pid]["expirou_ts"] = (
            srv._PEDIDOS[pid]["expirou_ts"] - srv._PRAZO_PEDIDO_S - 1)
        srv._podar_pedidos()
        self.assertNotIn(pid, srv._PEDIDOS)


class TestPrazoDoCliente(unittest.TestCase):
    def test_teto_do_cliente_cobre_a_cadeia_documentada(self):
        m = re.search(r"PEDIDO_PRAZO_MS=(\d+), PEDIDO_TETO_MS=(\d+)", JS)
        self.assertIsNotNone(m, "constantes do prazo ausentes")
        aviso, teto = int(m.group(1)), int(m.group(2))
        self.assertEqual(aviso, 12000)
        self.assertGreaterEqual(teto, 24000 + 4000)
        self.assertLessEqual(teto, srv._PRAZO_PEDIDO_S * 1000)

    def test_no_teto_o_cliente_descarta_no_servidor(self):
        self.assertIn("fetch(url()+'/conversa/descartar?id='", JS)
        self.assertIn("descartarPedido(pid,turno)", JS)
        self.assertRegex(JS, r"fetch\(url\(\)\+'/conversa/descartar\?id='")
        PY = (R / "agentes" / "zeus_app_servidor.py").read_text(encoding="utf-8")
        self.assertRegex(PY, r'rota\.path == "/conversa/descartar"')

    def test_aviso_visivel_depois_dos_12s(self):
        self.assertIn("Date.now()-st.inicio>=PEDIDO_PRAZO_MS", JS)
        self.assertIn("status('ainda entendendo')", JS)

    def test_fala_diz_abandono_e_nao_cancelamento(self):
        """v88g (Toqi 26/12): o descarte joga o valor fora; a cadeia que
        ja roda nao e interrompida. A fala nao pode prometer cancelamento."""
        self.assertNotIn("cancelei o pedido", JS)
        self.assertIn("deixei esse pedido de lado", JS)
        self.assertIn("a resposta nao vem mais", JS)

    def test_docstring_do_servidor_declara_o_limite(self):
        PY = (R / "agentes" / "zeus_app_servidor.py").read_text(encoding="utf-8")
        trecho = PY[PY.index("def pedido_descartar"):PY.index("def _pedido_fechar")]
        self.assertIn("NAO interrompe a cadeia", trecho.replace("nao interrompe", "NAO interrompe"))
        self.assertIn("abandona o pedido", trecho)


if __name__ == "__main__":
    unittest.main()

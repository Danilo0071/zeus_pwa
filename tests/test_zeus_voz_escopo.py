# -*- coding: utf-8 -*-
"""v88 escopo do pedido da voz (revisao do Toqi, 26/12).

Antes: o id do pedido sozinho abria status/resultado pra qualquer token
pareado valido que o tivesse. Agora o dono do pedido e derivado do
token NO SERVIDOR, e o poll de outro dono responde "unknown".

Tambem separa o que faltava:
  request_state = pending | completed | expired | unknown
  (expirado NAO e a mesma coisa que desconhecido)
"""
import sys
import time
import unittest
from pathlib import Path

R = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(R / "agentes"))

import zeus_app_servidor as srv  # noqa: E402


class TestEscopoDoPedido(unittest.TestCase):
    def setUp(self):
        srv._PEDIDOS.clear()

    def tearDown(self):
        srv._PEDIDOS.clear()

    def test_pendente_e_completo_para_o_dono(self):
        pid = srv._pedido_novo(owner="tokA", conversa_id="conv1")
        self.assertEqual(srv.pedido_status(pid, "tokA"), ("pending", None))
        srv._pedido_concluir(pid, {"resposta": "oi"})
        estado, resultado = srv.pedido_status(pid, "tokA")
        self.assertEqual(estado, "completed")
        self.assertEqual(resultado, {"resposta": "oi"})

    def test_outro_token_pareado_nao_ve_o_pedido(self):
        pid = srv._pedido_novo(owner="tokA")
        srv._pedido_concluir(pid, {"resposta": "segredo do Danilo"})
        self.assertEqual(srv.pedido_status(pid, "tokB"), ("unknown", None))
        self.assertIsNone(srv.pedido_pronto(pid, "tokB"))
        self.assertEqual(srv.pedido_pronto(pid, "tokA"),
                         {"resposta": "segredo do Danilo"})

    def test_id_desconhecido_nao_vira_expirado(self):
        self.assertEqual(srv.pedido_status("naoexiste", "tokA"),
                         ("unknown", None))
        self.assertEqual(srv.pedido_status("", "tokA"), ("unknown", None))

    def test_expirado_e_diferente_de_desconhecido(self):
        pid = srv._pedido_novo(owner="tokA")
        srv._PEDIDOS[pid]["criado_ts"] -= srv._PRAZO_PEDIDO_S + 1
        srv._podar_pedidos()
        self.assertEqual(srv.pedido_status(pid, "tokA"), ("expired", None))
        self.assertEqual(srv.pedido_status(pid, "tokB"), ("unknown", None))
        self.assertIsNone(srv.pedido_pronto(pid, "tokA"))

    def test_expirado_some_depois_da_carencia(self):
        pid = srv._pedido_novo(owner="tokA")
        srv._PEDIDOS[pid]["criado_ts"] -= srv._PRAZO_PEDIDO_S + 1
        srv._podar_pedidos()
        srv._PEDIDOS[pid]["expirou_ts"] = time.time() - srv._PRAZO_PEDIDO_S - 1
        srv._podar_pedidos()
        self.assertNotIn(pid, srv._PEDIDOS)

    def test_conclusao_tardia_nao_ressuscita_expirado(self):
        pid = srv._pedido_novo(owner="tokA")
        srv._PEDIDOS[pid]["criado_ts"] -= srv._PRAZO_PEDIDO_S + 1
        srv._podar_pedidos()
        srv._pedido_concluir(pid, {"resposta": "tarde"})
        self.assertEqual(srv.pedido_status(pid, "tokA"), ("expired", None))


class TestPollDoPedido(unittest.TestCase):
    """A rota real: mesmo servidor, mesma auth, dois tokens pareados."""

    def setUp(self):
        import json
        import socket
        import urllib.error
        import urllib.request

        self.json = json
        self.urllib_request = urllib.request
        self.urllib_error = urllib.error
        self._antes = srv._atalho_v88
        self._prazo = srv._PRAZO_CONVERSA_S
        srv._atalho_v88 = lambda *a, **k: None
        srv._PRAZO_CONVERSA_S = 0.15  # forca o caminho do pedido
        srv._entender_original = srv.entender_e_executar

        def lento(texto, contexto=None, spotify_comando=None):
            time.sleep(0.4)
            return {"resposta": "resposta final", "acao": "conversa"}

        srv.entender_e_executar = lento
        with srv._LOCK:
            srv._TOKENS_HASH.add(srv._hash("tokB"))
        s = socket.socket()
        s.bind(("127.0.0.1", 0))
        self.porta = s.getsockname()[1]
        s.close()
        self.http = srv.iniciar(porta=self.porta, token="tokA")
        time.sleep(0.2)

    def tearDown(self):
        srv._atalho_v88 = self._antes
        srv._PRAZO_CONVERSA_S = self._prazo
        srv.entender_e_executar = srv._entender_original
        try:
            self.http.shutdown()
            self.http.server_close()
        except Exception:
            pass

    def _post(self, tok):
        req = self.urllib_request.Request(
            "http://127.0.0.1:%d/conversa" % self.porta,
            data=self.json.dumps({"texto": "oi"}).encode(),
            headers={"Content-Type": "application/json",
                     "X-Zeus-Token": tok, "X-Zeus-Rapido": "1",
                     "X-Zeus-Conversa": "conv-1"})
        with self.urllib_request.urlopen(req, timeout=15) as r:
            return self.json.loads(r.read() or b"{}")

    def _get(self, pid, tok):
        req = self.urllib_request.Request(
            "http://127.0.0.1:%d/conversa/pronto?id=%s" % (self.porta, pid),
            headers={"X-Zeus-Token": tok})
        try:
            with self.urllib_request.urlopen(req, timeout=15) as r:
                return self.json.loads(r.read() or b"{}")
        except self.urllib_error.HTTPError as e:
            return {"http": e.code}

    def test_poll_de_outro_token_nao_entrega(self):
        ack = self._post("tokA")
        pid = ack.get("pedido")
        self.assertFalse(ack.get("final"), ack)
        self.assertTrue(pid)
        self.assertEqual(self._get(pid, "tokA").get("request_state"),
                         "pending")
        self.assertEqual(self._get(pid, "tokB").get("request_state"),
                         "unknown")
        time.sleep(0.9)
        pronto = self._get(pid, "tokA")
        self.assertTrue(pronto.get("final"))
        self.assertEqual(pronto.get("request_state"), "completed")
        self.assertEqual(self._get(pid, "tokB").get("request_state"),
                         "unknown")

    def test_id_desconhecido_responde_unknown(self):
        self.assertEqual(self._get("naoexiste", "tokA").get("request_state"),
                         "unknown")


if __name__ == "__main__":
    unittest.main(verbosity=2)

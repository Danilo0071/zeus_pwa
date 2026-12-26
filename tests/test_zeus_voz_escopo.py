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

    def _get(self, pid, tok, conversa="conv-1"):
        _h = {"X-Zeus-Token": tok}
        if conversa:
            _h["X-Zeus-Conversa"] = conversa
        req = self.urllib_request.Request(
            "http://127.0.0.1:%d/conversa/pronto?id=%s" % (self.porta, pid),
            headers=_h)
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

    def test_poll_de_outro_turno_nao_entrega(self):
        """v88c (Toqi 26/12): com o pid na mao, mas noutro turno, o
        resultado nao sai; o mesmo id de turno entrega."""
        ack = self._post("tokA")
        pid = ack.get("pedido")
        self.assertTrue(pid, ack)
        self.assertEqual(self._get(pid, "tokA", "conv-2").get("request_state"),
                         "unknown")
        time.sleep(0.9)
        certo = self._get(pid, "tokA", "conv-1")
        self.assertEqual(certo.get("request_state"), "completed")
        self.assertEqual(self._get(pid, "tokA", "conv-2").get("request_state"),
                         "unknown")

    def test_poll_sem_id_de_turno_continua_pelo_dono(self):
        """Cliente antigo (sem X-Zeus-Conversa) segue valendo: o dono do
        token/sessao decide."""
        ack = self._post("tokA")
        pid = ack.get("pedido")
        self.assertTrue(pid, ack)
        self.assertEqual(self._get(pid, "tokA", "").get("request_state"),
                         "pending")


if __name__ == "__main__":
    unittest.main(verbosity=2)


class TestSessaoPorPareamento(unittest.TestCase):
    """Toqi 26/12: com `_token_estavel()` ativo todos os aparelhos
    apresentam o mesmo token HMAC; o token nao separa aparelhos. A
    sessao do pareamento (emitida pelo servidor) passa a ser o dono."""

    def setUp(self):
        srv._PEDIDOS.clear()
        srv._SESSOES.clear()
        self.tok = srv._token_estavel() or "token-fixo-do-teste"
        original = srv._token_estavel
        srv._token_estavel = lambda: self.tok
        self._orig = original
        # arquivo de tokens isolado: o teste nao mexe no ~ real
        import tempfile
        self._dir = tempfile.mkdtemp()
        self._env = srv.os.environ.get("ZEUS_APP_TOKENS_FILE")
        srv.os.environ["ZEUS_APP_TOKENS_FILE"] = srv.os.path.join(
            self._dir, "tokens.json")
        srv._TOKENS_HASH.clear()

    def tearDown(self):
        srv._token_estavel = self._orig
        srv._PEDIDOS.clear()
        srv._SESSOES.clear()
        srv._TOKENS_HASH.clear()
        if self._env is None:
            srv.os.environ.pop("ZEUS_APP_TOKENS_FILE", None)
        else:
            srv.os.environ["ZEUS_APP_TOKENS_FILE"] = self._env

    def _parear(self):
        codigo = srv.gerar_codigo_pareamento()
        return srv.parear(codigo)

    def test_pareamentos_tem_mesmo_token_e_sessoes_diferentes(self):
        tok_a, sid_a = self._parear()
        tok_b, sid_b = self._parear()
        self.assertEqual(tok_a, tok_b)
        self.assertNotEqual(sid_a, sid_b)

    def test_dono_vem_da_sessao_do_pareamento(self):
        _tok, sid_a = self._parear()
        _tok, sid_b = self._parear()
        dono_a = srv.owner_do_pedido(self.tok, sid_a)
        dono_b = srv.owner_do_pedido(self.tok, sid_b)
        self.assertEqual(dono_a, "pareamento|" + sid_a)
        self.assertNotEqual(dono_a, dono_b)

    def test_pedido_de_um_aparelho_nao_abre_para_outro(self):
        _tok, sid_a = self._parear()
        _tok, sid_b = self._parear()
        pid = srv._pedido_novo(owner=srv.owner_do_pedido(self.tok, sid_a))
        srv._pedido_concluir(pid, {"resposta": "resposta do aparelho A"})
        self.assertEqual(
            srv.pedido_status(pid, srv.owner_do_pedido(self.tok, sid_b)),
            ("unknown", None))
        self.assertEqual(
            srv.pedido_status(pid, srv.owner_do_pedido(self.tok, sid_a))[0],
            "completed")

    def test_sessao_inventada_pelo_cliente_nao_vale(self):
        self.assertEqual(
            srv.owner_do_pedido(self.tok, "sid-inventado"),
            srv._sessao_servidor(self.tok))

    def test_sessao_de_outro_token_nao_vale(self):
        _tok, sid_a = self._parear()
        with srv._LOCK:
            srv._SESSOES[sid_a]["token_hash"] = srv._hash("outro-token")
        self.assertEqual(
            srv.owner_do_pedido(self.tok, sid_a),
            srv._sessao_servidor(self.tok))

    def test_sem_sessao_continua_como_antes(self):
        self.assertEqual(srv.owner_do_pedido(self.tok, ""),
                         srv._sessao_servidor(self.tok))

    # --- v88b: segunda ressalva do Toqi (26/12) -------------------------
    def test_fluxo_assincrono_sem_sid_nao_usa_token_compartilhado(self):
        """Com token estavel ativo o token e igual em todo aparelho:
        sem sid o fluxo da voz nao pode herdar dono do token."""
        self.assertEqual(
            srv.owner_do_pedido(self.tok, "", exigir_sid=True), "")
        _tok, sid_a = self._parear()
        self.assertEqual(srv.owner_do_pedido(self.tok, sid_a, exigir_sid=True),
                         "pareamento|" + sid_a)

    def test_fluxo_assincrono_recusa_sid_inventado(self):
        self.assertEqual(
            srv.owner_do_pedido(self.tok, "sid-inventado", exigir_sid=True), "")

    def test_sid_sobrevive_ao_restart(self):
        """O mapa em memoria cai no restart; o sid gravado no arquivo
        devolve o mesmo dono, sem parear de novo."""
        _tok, sid_a = self._parear()
        srv._SESSOES.clear()   # simula processo novo
        self.assertEqual(srv.owner_do_pedido(self.tok, sid_a, exigir_sid=True),
                         "pareamento|" + sid_a)

    def test_sem_token_estavel_token_unico_ainda_vale(self):
        """Token unico por aparelho (sem segredo de ambiente): o dono
        derivado do token continua atendendo o fluxo assincrono."""
        srv._token_estavel = lambda: ""
        self.assertEqual(
            srv.owner_do_pedido("token-unico-do-aparelho", "", exigir_sid=True),
            srv._sessao_servidor("token-unico-do-aparelho"))

    def test_falha_ao_gravar_tokens_nao_derruba_o_pareamento(self):
        """Toqi 26/12: _salvar_tokens engolia a excecao em silencio. A
        falha continua sem derrubar o pareamento, mas agora devolve
        False e avisa no stderr (sem dado de token)."""
        srv.os.environ["ZEUS_APP_TOKENS_FILE"] = "/proc/zeus-nao-existe/t.json"
        codigo = srv.gerar_codigo_pareamento()
        tok, sid = srv.parear(codigo)
        self.assertTrue(tok and sid)
        self.assertFalse(srv._salvar_tokens())
        srv.os.environ["ZEUS_APP_TOKENS_FILE"] = srv.os.path.join(
            self._dir, "tokens.json")
        self.assertTrue(srv._salvar_tokens())

    def test_arquivo_antigo_em_lista_continua_legivel(self):
        caminho = srv.os.environ["ZEUS_APP_TOKENS_FILE"]
        with open(caminho, "w") as f:
            srv.json.dump([srv._hash(self.tok)], f)
        srv._TOKENS_HASH.clear()
        self.assertTrue(srv.token_valido(self.tok))

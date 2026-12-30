# -*- coding: utf-8 -*-
"""v104: primeiro som rapido e nada pendurado no caminho da voz.

Queixa do dono (29/12): a voz do Zeus falha e demora muito a falar.
Aqui a medida e offline, com dublês (sem rede real):
  * STT final      = 0,15s (texto ja veio no interim)
  * LLM            = 2,50s (cadeia longa, caminho lento)
  * TTS 1o pedaco  = 0,85s
O caminho comum (fala reconhecida, sem busca) tem que fechar abaixo de
2,0s: o servidor real responde pelo atalho local em milissegundos.
O teste FALHA se passar do limite.
"""
import json
import socket
import sys
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

R = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(R / "agentes"))

import zeus_app_servidor as srv  # noqa: E402

LIMITE_PRIMEIRO_SOM_S = 2.0
STT_DUBLE_S = 0.15
TTS_DUBLE_S = 0.85
LLM_LENTA_S = 2.5

INTERPRETACAO_CONVERSA = {
    "intencao": "conversa", "confianca": 0.9, "entidades": {},
    "ambiguidades": [], "texto_corrigido": "x",
    "resposta_conversa": "Conversa de teste pronta.",
}


def _porta_livre():
    s = socket.socket()
    try:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]
    finally:
        s.close()


def _post(porta, caminho, corpo, headers):
    req = urllib.request.Request(
        "http://127.0.0.1:%d%s" % (porta, caminho),
        data=json.dumps(corpo).encode(), method="POST",
        headers=dict({"Content-Type": "application/json"}, **headers))
    with urllib.request.urlopen(req, timeout=15) as r:
        return json.loads(r.read() or b"{}")


def _get(porta, caminho, headers):
    req = urllib.request.Request(
        "http://127.0.0.1:%d%s" % (porta, caminho), headers=headers)
    with urllib.request.urlopen(req, timeout=15) as r:
        return json.loads(r.read() or b"{}")


class _ComServidor(unittest.TestCase):
    """Servidor real (iniciar) com LLM/busca/memoria dublados."""

    def setUp(self):
        self._antes = {}
        for nome in ("_llm_diag", "_buscar_web_diag", "_rss_noticia",
                     "_http_get_json", "_memoria_ler", "_memoria_salvar",
                     "_entendimento_timeout_s"):
            self._antes[nome] = getattr(srv, nome)

        def llm_lenta(_prompt, tokens=120, classe=None, meta=None):
            time.sleep(LLM_LENTA_S)
            return json.dumps(INTERPRETACAO_CONVERSA), ""

        srv._llm_diag = llm_lenta
        srv._buscar_web_diag = lambda _q: ("", "sem rede no teste")
        srv._rss_noticia = lambda _q: ("", "sem rede no teste")
        srv._http_get_json = lambda url, timeout=8: {}
        srv._memoria_ler = lambda chave: None
        srv._memoria_salvar = lambda chave, obj: False
        srv._entendimento_timeout_s = lambda: 10.0
        srv._ZE_ESTADO_SERVIDOR.clear()
        srv._PEDIDOS.clear()

        self.token = "tok-teste-v104"
        self.porta = _porta_livre()
        self.http = srv.iniciar(porta=self.porta, token=self.token)

    def tearDown(self):
        try:
            self.http.shutdown()
            self.http.server_close()
        except Exception:
            pass
        for nome, valor in self._antes.items():
            setattr(srv, nome, valor)
        srv._ZE_ESTADO_SERVIDOR.clear()
        srv._PEDIDOS.clear()


class TestAtalhoLocalSemLLM(_ComServidor):
    def test_relogio_responde_na_hora_sem_llm(self):
        t0 = time.monotonic()
        r = srv._atalho_v104("que horas sao", {})
        decorrido = time.monotonic() - t0
        self.assertIsNotNone(r)
        self.assertIn("Agora sao", r["resposta"])
        self.assertLess(decorrido, 0.2, "atalho local esperou LLM")

    def test_conversa_social_responde_na_hora(self):
        t0 = time.monotonic()
        r = srv.resposta_com_prazo("tudo bem?", {}, prazo=1.2)
        decorrido = time.monotonic() - t0
        self.assertTrue(r.get("final"))
        self.assertNotEqual(r.get("fonte"), "ack")
        self.assertLess(decorrido, 0.4)


class TestPrazoDaVoz(_ComServidor):
    def test_cadeia_longa_nao_segura_o_primeiro_som(self):
        antes = srv._PRAZO_CONVERSA_S
        srv._PRAZO_CONVERSA_S = 0.4
        try:
            t0 = time.monotonic()
            r = srv.resposta_com_prazo("me explica como funciona a corretora",
                                       {}, prazo=0.4, owner="dono1",
                                       conversa_id="turno1")
            decorrido = time.monotonic() - t0
        finally:
            srv._PRAZO_CONVERSA_S = antes
        self.assertFalse(r.get("final"), r)
        self.assertEqual(r.get("resposta"), srv.FRASE_ACK)
        self.assertTrue(r.get("pedido"))
        self.assertLess(decorrido, 0.9, "o pedido esperou a cadeia inteira")
        # A resposta de verdade chega depois, pelo pedido.
        pronto = None
        limite = time.monotonic() + LLM_LENTA_S * 2 + 5
        while time.monotonic() < limite:
            pronto = srv.pedido_pronto(r["pedido"], "dono1", "turno1")
            if pronto:
                break
            time.sleep(0.05)
        self.assertIsNotNone(pronto, "pedido nunca ficou pronto")
        self.assertIn("Conversa de teste pronta", pronto["resposta"])

    def test_pedido_de_outro_dono_ou_turno_nao_vaza(self):
        r = srv.resposta_com_prazo("me explica como funciona a corretora",
                                   {}, prazo=0.2, owner="dono1",
                                   conversa_id="turno1")
        pid = r["pedido"]
        self.assertEqual(srv.pedido_status(pid, "dono2", "turno1"),
                         ("unknown", None))
        self.assertEqual(srv.pedido_status(pid, "dono1", "outro-turno"),
                         ("unknown", None))
        self.assertIsNone(srv.pedido_pronto(pid, "dono2", "turno1"))

    def test_pedido_desconhecido_nao_inventa(self):
        self.assertIsNone(srv.pedido_pronto("nao-existe"))
        self.assertIsNone(srv.pedido_pronto(""))


class TestPrimeiroSomPelaRotaReal(_ComServidor):
    """Fim da fala -> primeiro som, na rota HTTP real do app."""

    def test_caminho_comum_abaixo_de_2s(self):
        auth = {"X-Zeus-Token": self.token, "X-Zeus-Rapido": "1",
                "X-Zeus-Conversa": "turno-comum"}
        t_fim_da_fala = time.monotonic()
        time.sleep(STT_DUBLE_S)  # STT final dublado
        r = _post(self.porta, "/conversa",
                  {"texto": "que horas sao", "contexto": {}}, auth)
        self.assertTrue(r.get("final"), r)
        self.assertIn("Agora sao", r.get("resposta", ""))
        time.sleep(TTS_DUBLE_S)  # TTS 1o pedaco dublado
        total = time.monotonic() - t_fim_da_fala
        self.assertLess(
            total, LIMITE_PRIMEIRO_SOM_S,
            "primeiro som em %.2fs (limite %.1fs)" % (total,
                                                      LIMITE_PRIMEIRO_SOM_S))

    def test_rota_lenta_responde_ack_e_entrega_pelo_pedido(self):
        auth = {"X-Zeus-Token": self.token, "X-Zeus-Rapido": "1",
                "X-Zeus-Conversa": "turno-lento"}
        antes = srv._PRAZO_CONVERSA_S
        srv._PRAZO_CONVERSA_S = 0.4
        try:
            t0 = time.monotonic()
            r = _post(self.porta, "/conversa",
                      {"texto": "me explica como funciona a corretora",
                       "contexto": {}}, auth)
            decorrido = time.monotonic() - t0
        finally:
            srv._PRAZO_CONVERSA_S = antes
        self.assertFalse(r.get("final"), r)
        self.assertEqual(r.get("resposta"), srv.FRASE_ACK)
        self.assertLess(decorrido, 1.2)
        pid = r.get("pedido")
        pronto = None
        limite = time.monotonic() + LLM_LENTA_S * 2 + 6
        while time.monotonic() < limite:
            d = _get(self.porta, "/conversa/pronto?id=" + pid,
                     {"X-Zeus-Token": self.token,
                      "X-Zeus-Conversa": "turno-lento"})
            if d.get("final"):
                pronto = d
                break
            time.sleep(0.1)
        self.assertIsNotNone(pronto, "resposta completa nunca chegou")
        self.assertIn("Conversa de teste pronta", pronto["resposta"])
        self.assertEqual(pronto.get("request_state"), "completed")

    def test_poll_com_turno_errado_nao_entrega(self):
        auth = {"X-Zeus-Token": self.token, "X-Zeus-Rapido": "1",
                "X-Zeus-Conversa": "turno-certo"}
        antes = srv._PRAZO_CONVERSA_S
        srv._PRAZO_CONVERSA_S = 0.2
        try:
            r = _post(self.porta, "/conversa",
                      {"texto": "me explica como funciona a corretora",
                       "contexto": {}}, auth)
        finally:
            srv._PRAZO_CONVERSA_S = antes
        pid = r["pedido"]
        d = _get(self.porta, "/conversa/pronto?id=" + pid,
                 {"X-Zeus-Token": self.token, "X-Zeus-Conversa": "outro"})
        self.assertFalse(d.get("final"))
        self.assertEqual(d.get("request_state"), "unknown")

    def test_desistir_descarta_pedido(self):
        auth = {"X-Zeus-Token": self.token, "X-Zeus-Rapido": "1",
                "X-Zeus-Conversa": "turno-descarte"}
        antes = srv._PRAZO_CONVERSA_S
        srv._PRAZO_CONVERSA_S = 0.2
        try:
            r = _post(self.porta, "/conversa",
                      {"texto": "me explica como funciona a corretora",
                       "contexto": {}}, auth)
        finally:
            srv._PRAZO_CONVERSA_S = antes
        pid = r["pedido"]
        d = _get(self.porta, "/conversa/descartar?id=" + pid,
                 {"X-Zeus-Token": self.token,
                  "X-Zeus-Conversa": "turno-descarte"})
        self.assertTrue(d.get("ok"))
        time.sleep(LLM_LENTA_S * 2 + 0.5)  # cadeia termina depois
        p = _get(self.porta, "/conversa/pronto?id=" + pid,
                 {"X-Zeus-Token": self.token,
                  "X-Zeus-Conversa": "turno-descarte"})
        self.assertFalse(p.get("final"))
        self.assertEqual(p.get("request_state"), "discarded")

    def test_sem_pareamento_a_rota_nao_vaza_resposta(self):
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            _post(self.porta, "/conversa", {"texto": "que horas sao"},
                  {"X-Zeus-Token": "token-errado", "X-Zeus-Rapido": "1"})
        self.assertEqual(ctx.exception.code, 403)


class TestNadaPendurado(unittest.TestCase):
    """Nenhuma chamada externa sem prazo: e o que trava a sessao."""

    def test_servidor_sem_urlopen_ilimitado(self):
        src = (R / "agentes" / "zeus_app_servidor.py").read_text(
            encoding="utf-8", errors="ignore")
        trechos = src.split("urlopen(")[1:]
        self.assertTrue(trechos)
        for trecho in trechos:
            self.assertIn("timeout=", trecho.split(")")[0] + ")",
                          "urlopen sem timeout: " + trecho[:80])

    def test_cliente_com_prazo_em_stt_e_conversa(self):
        js = (R / "zeus-app-fix.js").read_text(encoding="utf-8",
                                               errors="ignore")
        self.assertIn("X-Zeus-Rapido", js)
        self.assertIn("/conversa/pronto", js)
        self.assertIn("voz_primeiro_som_ms", js)
        # /stt e /conversa com AbortController (prazo), nao espera infinita
        trecho_stt = js[js.index("function transcrever(blob,final)"):]
        self.assertIn("AbortController", trecho_stt[:900])
        trecho_conversa = js[js.index("function conversaServidor("):]
        self.assertIn("AbortController", trecho_conversa[:1200])
        self.assertNotIn("conversaServidor(texto,30000)", js)

    def test_poll_do_pedido_tem_teto_absoluto_e_descarte(self):
        js = (R / "zeus-app-fix.js").read_text(encoding="utf-8",
                                               errors="ignore")
        self.assertIn("PEDIDO_TETO_MS=30000", js)
        self.assertIn("PEDIDO_PRAZO_MS=12000", js)
        self.assertIn("/conversa/descartar", js)
        # corpo do poll lido dentro da corrida (x.json dentro de Promise.race)
        trecho = js[js.index("function esperarPedido("):]
        self.assertIn("Promise.race([corpo,relogio])", trecho[:4000])
        self.assertIn("x.json()", trecho[:4000])


if __name__ == "__main__":
    unittest.main(verbosity=2)

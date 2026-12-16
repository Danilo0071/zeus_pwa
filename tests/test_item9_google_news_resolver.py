"""Item 9: wrapper Google News resolve p/ publisher antes de abrir.

Sonda 16/12 pos-#462/#464: google-news-rss=n6, corpo curto 0 em
todos. Causa: link do RSS e intersticial 200 do Google (destino so
via JS/RPC Fbv4je), nao redirect HTTP; abrir direto nunca chega ao
publisher. Estes testes provam a resolucao sem rede e que o gate de
fonte conferida (link final + trecho do corpo com valor + hoje)
continua igual.
"""
import base64
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))

from agentes import zeus_pesquisa_fonte as p  # noqa: E402

WRAPPER = ("https://news.google.com/rss/articles/"
           "CBMi-token-opaco-de-teste?oc=5")
PUBLISHER = "https://exemplo.com.br/economia/selic-hoje"
PAGINA_ARTIGO = ('<html><body><c-wiz data-n-a-id="CBMi-token-opaco-de-teste" '
                 'data-n-a-ts="1765900000" data-n-a-sg="assinatura123">'
                 '</c-wiz></body></html>')
RESPOSTA_RPC = (")]}'\n\n321\n"
                + json.dumps([["wrb.fr", "Fbv4je",
                               json.dumps(["garturlres",
                                           PUBLISHER + "?a=1&b=2", 1]),
                               None, None, None, "generic"]])
                + "\n")
CORPO = ("<html><head><title>Selic hoje</title></head><body>"
         "<p>O comite manteve a taxa selic hoje em 13,75% ao ano, "
         "segundo comunicado oficial publicado apos a reuniao desta "
         "semana no pais.</p></body></html>")


class TestResolverGoogleNews(unittest.TestCase):
    def test_legado_offline_sem_rede(self):
        destino = PUBLISHER.encode()
        bruto = b"\x08\x13\x22" + bytes([len(destino)]) + destino \
            + b"\xd2\x01\x00"
        artigo_id = base64.urlsafe_b64encode(bruto).decode().rstrip("=")
        url, erro = p._resolver_google_news(
            "https://news.google.com/rss/articles/" + artigo_id,
            http_get=lambda u: self.fail("legado nao pode ir a rede"))
        self.assertEqual((url, erro), (PUBLISHER, ""))

    def test_batchexecute_resolve_token_opaco(self):
        vistos = {}

        def get(u):
            vistos["get"] = u
            return 200, PAGINA_ARTIGO, u

        def post(u, campos):
            vistos["post_url"] = u
            vistos["f_req"] = campos["f.req"]
            return 200, RESPOSTA_RPC

        url, erro = p._resolver_google_news(
            WRAPPER, http_get=get, http_post=post)
        self.assertEqual(erro, "")
        self.assertEqual(url, PUBLISHER + "?a=1&b=2")
        self.assertIn("batchexecute?rpcids=Fbv4je", vistos["post_url"])
        interno = json.loads(json.loads(vistos["f_req"])[0][0][1])
        self.assertEqual(interno[0], "garturlreq")
        self.assertEqual(interno[2], "CBMi-token-opaco-de-teste")
        self.assertEqual(interno[3], 1765900000)
        self.assertEqual(interno[4], "assinatura123")

    def test_get_que_ja_cai_no_publisher_usa_final(self):
        url, erro = p._resolver_google_news(
            WRAPPER, http_get=lambda u: (200, CORPO, PUBLISHER))
        self.assertEqual((url, erro), (PUBLISHER, ""))

    def test_sem_assinatura_erro_nomeado(self):
        url, erro = p._resolver_google_news(
            WRAPPER,
            http_get=lambda u: (200, "<html><body>intersticial</body>"
                                "</html>", u))
        self.assertEqual(url, "")
        self.assertIn("data-n-a-sg/ts", erro)

    def test_http_429_nomeado_sem_inventar(self):
        url, erro = p._resolver_google_news(
            WRAPPER, http_get=lambda u: (429, "", u))
        self.assertEqual((url, erro), ("", "HTTP 429 na pagina do artigo"))

    def test_nao_wrapper_nao_resolve(self):
        self.assertEqual(p._id_google_news(PUBLISHER), "")
        url, erro = p._resolver_google_news(PUBLISHER)
        self.assertEqual(url, "")
        self.assertIn("nao e wrapper", erro)


class TestAbrirDiretoGoogleNews(unittest.TestCase):
    def _com_mocks(self, resolver, http_final):
        antigos = (p._resolver_google_news, p._http_texto_final)
        p._resolver_google_news = resolver
        p._http_texto_final = http_final
        try:
            return p._abrir_direto(WRAPPER)
        finally:
            p._resolver_google_news, p._http_texto_final = antigos

    def test_abre_corpo_do_publisher_nao_do_wrapper(self):
        abertas = []

        def http_final(u, timeout=12):
            abertas.append(u)
            return 200, CORPO, u

        r = self._com_mocks(lambda u: (PUBLISHER, ""), http_final)
        self.assertTrue(r["ok"], r)
        self.assertEqual(abertas, [PUBLISHER])
        self.assertEqual(r["url_final"], PUBLISHER)
        self.assertEqual(r["url_resolvida"], PUBLISHER)
        self.assertIn("13,75%", r["texto"])
        self.assertEqual(r["origem_texto"], "corpo_pagina")

    def test_nao_resolveu_erro_exato_e_nao_abre_wrapper(self):
        r = self._com_mocks(
            lambda u: ("", "HTTP 429 na pagina do artigo"),
            lambda u, timeout=12: self.fail("nao pode abrir o wrapper"))
        self.assertFalse(r["ok"])
        self.assertEqual(
            r["erro"],
            "google-news nao resolveu: HTTP 429 na pagina do artigo")

    def test_fonte_conferida_via_google_news_resolvido(self):
        # Gate intacto: link final do publisher + trecho do corpo
        # com valor + hoje. So muda chegar ao corpo.
        def buscar(c, l):
            return {"resultados": [{
                "titulo": "Selic hoje", "url": WRAPPER,
                "descricao": "taxa selic hoje",
                "fonte": "google-news-rss"}], "erros": {}, "fontes": {}}

        antigos = (p._resolver_google_news, p._http_texto_final)
        p._resolver_google_news = lambda u: (PUBLISHER, "")
        p._http_texto_final = lambda u, timeout=12: (200, CORPO, u)
        try:
            r = p.pesquisar_com_fonte(
                "taxa selic hoje", buscar=buscar, abrir=p._abrir_direto)
        finally:
            p._resolver_google_news, p._http_texto_final = antigos
        self.assertTrue(r["ok"], r)
        self.assertEqual(r["url"], PUBLISHER)
        self.assertIn("13,75%", r["trecho"])
        self.assertTrue(r["sha256"])


if __name__ == "__main__":
    unittest.main()

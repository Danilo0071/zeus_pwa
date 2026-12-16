"""Item 9: pesquisa na internet com fonte conferida (sem LLM).

Fonte conferida = URL publica que abre + palavra real da consulta no
texto da pagina + trecho copiado + hash do trecho. Sem isso e ok=False
com motivo exato por URL; nunca inventa fonte.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from agentes import zeus_pesquisa_fonte as p  # noqa: E402

PAGINA_OK = {
    "ok": True, "titulo": "Bitcoin - Wikipedia",
    "texto": ("Bitcoin e a primeira criptomoeda descentralizada. O halving "
              "reduz a recompensa de bloco pela metade a cada 210 mil "
              "blocos, aproximadamente a cada quatro anos."),
    "fonte": "requests", "erro": "",
}


def _buscar(resultados, erros=None):
    def _fn(consulta, limite):
        return {"termo": consulta, "resultados": resultados,
                "fontes": {"duckduckgo": {"ok": True}},
                "erros": erros or {}, "ocultos": 0}
    return _fn


class TestPedido(unittest.TestCase):
    def test_pede_pesquisa_com_fonte(self):
        corpo = "**Buffy:** Zeus, pesquise bitcoin halving e traga a fonte"
        self.assertEqual(p.consulta_do_pedido(corpo), "bitcoin halving")

    def test_verbo_basta_sem_palavra_fonte(self):
        # Pedido sem a palavra "fonte" caia na resposta do LLM ("nao
        # tenho acesso em tempo real"), sem nunca pesquisar (revisao #157).
        corpo = "**Buffy:** Zeus, pesquise bitcoin halving"
        self.assertEqual(p.consulta_do_pedido(corpo), "bitcoin halving")

    def test_texto_sem_verbo_nao_e_pedido(self):
        corpo = "**Buffy:** a fonte do item 9 esta no #157"
        self.assertIsNone(p.consulta_do_pedido(corpo))

    def test_instrucao_de_entrega_nao_entra_na_consulta(self):
        # Sonda real de 08:50Z: o pedido inteiro virava consulta e o indice
        # devolvia vazio. "com fonte/e coloque" e entrega, nao consulta.
        corpo = ("**Buffy:** Zeus: pesquise na internet `selic hoje` com "
                 "fonte conferida e coloque neste comentario o link da "
                 "pagina, o trecho textual que sustenta o numero e o sha256.")
        self.assertEqual(p.consulta_do_pedido(corpo), "selic hoje")

    def test_crase_delimita_a_consulta(self):
        corpo = "Zeus, pesquise `taxa selic hoje` e traga a fonte"
        self.assertEqual(p.consulta_do_pedido(corpo), "taxa selic hoje")

    def test_consulta_longa_e_cortada(self):
        corpo = ("Zeus, pesquise cotacao do dolar hoje no site do banco "
                 "central com fonte")
        self.assertEqual(p.consulta_do_pedido(corpo),
                         "cotacao do dolar hoje no site do banco central")

    def test_verbo_no_meio_da_frase_extrai_a_consulta(self):
        corpo = ("**Buffy:** sonda do item 9. Zeus: pesquise selic hoje "
                 "com fonte")
        self.assertEqual(p.consulta_do_pedido(corpo), "selic hoje")

    def test_erro_mostra_diagnostico_das_fontes(self):
        # Sonda 3 (09:01Z) falhou com "indice vazio": sem diagnostico nao
        # da para saber se foi rede, HTTP ou pagina anti-bot.
        achado = {"resultados": [], "erros": {},
                  "fontes": {"duckduckgo": {"ok": True, "n_resultados": 0}}}
        r = p.pesquisar_com_fonte("selic hoje", buscar=lambda c, l: achado)
        self.assertFalse(r["ok"])
        self.assertIn("duckduckgo:ok/0", r["erro"])

    def test_bing_rss_le_os_itens(self):
        xml = ("<?xml version=\"1.0\"?><rss><channel><item>"
               "<title>Selic Hoje</title>"
               "<link>https://calculadoradejuros.com.br/selic-hoje/</link>"
               "<description>Hoje: Selic em 13,75%</description>"
               "</item></channel></rss>")
        itens, erro = p._buscar_bing_rss("selic hoje", 3,
                                         http_get=lambda url: (200, xml))
        self.assertEqual(erro, "")
        self.assertEqual(len(itens), 1)
        self.assertEqual(itens[0]["fonte"], "bing-rss")
        self.assertTrue(itens[0]["url"].startswith("https://"))
        self.assertIn("13,75", itens[0]["descricao"])

    def test_bing_rss_xml_invalido_nao_levanta(self):
        itens, erro = p._buscar_bing_rss("selic hoje", 3,
                                         http_get=lambda url: (200, "<html"))
        self.assertEqual(itens, [])
        self.assertEqual(erro, "xml invalido")
        itens, erro = p._buscar_bing_rss("selic hoje", 3,
                                         http_get=lambda url: (500, ""))
        self.assertEqual(itens, [])
        self.assertEqual(erro, "HTTP 500")

    def test_bing_rss_erro_http_500(self):
        itens, erro = p._buscar_bing_rss("selic hoje", 3,
                                         http_get=lambda url: (500, ""))
        self.assertEqual(itens, [])
        self.assertEqual(erro, "HTTP 500")

    def test_bing_rss_erro_xml_invalido(self):
        itens, erro = p._buscar_bing_rss("selic hoje", 3,
                                         http_get=lambda url: (200, "<html"))
        self.assertEqual(itens, [])
        self.assertEqual(erro, "xml invalido")

    def test_ddg_api_le_json_com_abstract_e_related(self):
        import json
        dado = {
            "Heading": "Selic",
            "AbstractURL": "https://pt.wikipedia.org/wiki/Selic",
            "AbstractText": "A Selic e a taxa basica de juros.",
            "RelatedTopics": [
                {"FirstURL": "https://exemplo.org/a",
                 "Text": "Topico A"},
                {"Name": "Grupo", "Topics": [
                    {"FirstURL": "https://exemplo.org/b",
                     "Text": "Topico B"}]},
            ],
        }
        itens, erro = p._buscar_ddg_api(
            "selic hoje", 5,
            http_get=lambda url: (200, json.dumps(dado)))
        self.assertEqual(erro, "")
        self.assertEqual(len(itens), 3)
        self.assertEqual(itens[0]["url"],
                         "https://pt.wikipedia.org/wiki/Selic")
        self.assertEqual(itens[0]["titulo"], "Selic")
        self.assertIn("taxa basica", itens[0]["descricao"])
        self.assertEqual(itens[0]["fonte"], "ddg-api")
        self.assertEqual(itens[1]["titulo"], "Topico A")
        self.assertEqual(itens[1]["url"], "https://exemplo.org/a")
        self.assertEqual(itens[2]["titulo"], "Topico B")
        self.assertEqual(itens[2]["url"], "https://exemplo.org/b")

    def test_ddg_api_json_invalido_devolve_erro(self):
        itens, erro = p._buscar_ddg_api(
            "selic hoje", 3,
            http_get=lambda url: (200, "isto nao e json"))
        self.assertEqual(itens, [])
        self.assertEqual(erro, "json invalido")

    def test_busca_cai_no_ddg_api_depois_do_bing_com_erro(self):
        class _Nav:
            @staticmethod
            def buscar_multi_motor(consulta, limite=5, fontes=None):
                return {"termo": consulta, "resultados": [], "erros": {},
                        "fontes": {"duckduckgo": {"ok": True,
                                                  "n_resultados": 0}}}
        ordem = []
        antigo_nav, antigo_bing, antigo_api, antigo_html = (
            p._navegador, p._buscar_bing_rss, p._buscar_ddg_api,
            p._buscar_bing_html)
        p._navegador = lambda: _Nav

        def _bing(consulta, limite):
            ordem.append("bing-rss")
            return [], "HTTP 500"

        def _ddg_api(consulta, limite):
            ordem.append("ddg-api")
            return ([{"titulo": "Selic Hoje",
                      "url": "https://exemplo.com/selic",
                      "descricao": "selic", "fonte": "ddg-api"}], "")

        def _bing_html(consulta, limite):
            ordem.append("bing-html")
            return [], "sem itens"

        p._buscar_bing_rss = _bing
        p._buscar_bing_html = _bing_html
        p._buscar_ddg_api = _ddg_api
        _novos = (p._buscar_tavily, p._buscar_google_news, p._buscar_mojeed,
                  p._buscar_wikipedia, p._buscar_searxng)
        p._buscar_tavily = lambda c, l: ([], "sem chave configurada")
        for _nome in ("_buscar_google_news", "_buscar_mojeed",
                      "_buscar_wikipedia", "_buscar_searxng"):
            setattr(p, _nome, lambda c, l, _n=_nome: (ordem.append(_n[8:]), ([], "sem itens"))[1])
        try:
            achado = p._buscar_padrao("selic hoje", 3)
        finally:
            p._navegador = antigo_nav
            p._buscar_bing_rss = antigo_bing
            p._buscar_bing_html = antigo_html
            p._buscar_ddg_api = antigo_api
            (p._buscar_tavily, p._buscar_google_news, p._buscar_mojeed,
             p._buscar_wikipedia, p._buscar_searxng) = _novos
        self.assertEqual(ordem, ["bing-rss", "bing-html", "google_news",
                                 "mojeed", "wikipedia", "searxng", "ddg-api"])
        self.assertEqual(len(achado["resultados"]), 1)
        self.assertEqual(achado["resultados"][0]["fonte"], "ddg-api")
        self.assertEqual(achado["erros"]["bing-rss"], "HTTP 500")
        self.assertFalse(achado["fontes"]["bing-rss"]["ok"])
        self.assertTrue(achado["fontes"]["ddg-api"]["ok"])

    def test_busca_cai_no_bing_quando_duckduckgo_vem_vazio(self):
        # Em IP de datacenter o DuckDuckGo devolve pagina anti-bot 200
        # sem link: o fallback tem de entrar, senao o item 9 nunca passa.
        class _Nav:
            @staticmethod
            def buscar_multi_motor(consulta, limite=5, fontes=None):
                return {"termo": consulta, "resultados": [], "erros": {},
                        "fontes": {"duckduckgo": {"ok": True,
                                                  "n_resultados": 0}}}
        antigo_nav, antigo_bing, antigo_tavily = (
            p._navegador, p._buscar_bing_rss, p._buscar_tavily)
        p._navegador = lambda: _Nav
        # Tavily e o 1o da fila: sem mock, chave no ambiente/rede real
        # pararia a fila antes do DuckDuckGo/Bing e o teste nao prova nada.
        p._buscar_tavily = lambda c, l: ([], "sem chave configurada")
        p._buscar_bing_rss = lambda consulta, limite: ([
            {"titulo": "Selic Hoje", "url": "https://exemplo.com/selic",
             "descricao": "selic", "fonte": "bing-rss"}], "")
        try:
            achado = p._buscar_padrao("selic hoje", 3)
        finally:
            p._navegador, p._buscar_bing_rss, p._buscar_tavily = (
                antigo_nav, antigo_bing, antigo_tavily)
        self.assertEqual(len(achado["resultados"]), 1)
        self.assertEqual(achado["resultados"][0]["fonte"], "bing-rss")

    def test_navegador_importa_no_formato_pacote(self):
        try:
            nav = p._navegador()
        except ModuleNotFoundError:
            # Pacote isolado fora do repo: autonomous_browser so existe
            # na main. No repo/CI o import tem de funcionar (sem skip).
            self.skipTest("autonomous_browser ausente fora do repo")
        self.assertTrue(callable(getattr(nav, "buscar_multi_motor", None)))
        self.assertTrue(callable(getattr(nav, "abrir_pagina_segura", None)))


class TestConferencia(unittest.TestCase):
    def test_fonte_conferida_com_trecho_e_hash(self):
        r = p.pesquisar_com_fonte(
            "bitcoin halving",
            buscar=_buscar([{"url": "https://pt.wikipedia.org/wiki/Bitcoin",
                             "titulo": "Bitcoin", "fonte": "duckduckgo"}]),
            abrir=lambda url: PAGINA_OK)
        self.assertTrue(r["ok"])
        self.assertEqual(r["url"], "https://pt.wikipedia.org/wiki/Bitcoin")
        self.assertIn(r["palavra"], r["trecho"].lower())
        self.assertIn(r["palavra"], ("bitcoin", "halving"))
        self.assertEqual(len(r["sha256"]), 16)
        self.assertIn("N::PESQUISA=ok", p.linha_neuralese(r))

    def test_hash_estavel_para_o_mesmo_trecho(self):
        abrir = lambda url: PAGINA_OK  # noqa: E731
        buscar = _buscar([{"url": "https://exemplo.org/a",
                           "titulo": "A", "fonte": "duckduckgo"}])
        r1 = p.pesquisar_com_fonte("bitcoin halving", buscar=buscar,
                                   abrir=abrir)
        r2 = p.pesquisar_com_fonte("bitcoin halving", buscar=buscar,
                                   abrir=abrir)
        self.assertEqual(r1["sha256"], r2["sha256"])

    def test_pagina_sem_a_consulta_reprova(self):
        r = p.pesquisar_com_fonte(
            "bitcoin halving",
            buscar=_buscar([{"url": "https://exemplo.org/x",
                             "titulo": "X", "fonte": "duckduckgo"}]),
            abrir=lambda url: {"ok": True, "titulo": "X",
                               "texto": "pagina de receitas de bolo"})
        self.assertFalse(r["ok"])
        self.assertIn("nao contem", r["tentativas"][0]["motivo"])

    def test_pagina_que_nao_abre_reprova_com_motivo(self):
        r = p.pesquisar_com_fonte(
            "bitcoin halving",
            buscar=_buscar([{"url": "https://exemplo.org/y",
                             "titulo": "Y", "fonte": "duckduckgo"}]),
            abrir=lambda url: {"ok": False, "erro": "HTTP 404",
                               "texto": "", "titulo": ""})
        self.assertFalse(r["ok"])
        self.assertIn("HTTP 404", r["tentativas"][0]["motivo"])
        self.assertIn("N::PESQUISA=falhou", p.linha_neuralese(r))

    def test_onion_nao_conta_como_fonte_publica(self):
        r = p.pesquisar_com_fonte(
            "bitcoin halving",
            buscar=_buscar([{"url": "http://abc.onion/x", "titulo": "x"}]),
            abrir=lambda url: PAGINA_OK)
        self.assertFalse(r["ok"])
        self.assertIn("nao publica", r["tentativas"][0]["motivo"])

    def test_segunda_fonte_confere_quando_a_primeira_falha(self):
        paginas = {"https://a.org/1": {"ok": False, "erro": "HTTP 500"},
                   "https://b.org/2": PAGINA_OK}
        r = p.pesquisar_com_fonte(
            "bitcoin halving",
            buscar=_buscar([{"url": "https://a.org/1", "titulo": "A"},
                            {"url": "https://b.org/2", "titulo": "B"}]),
            abrir=lambda url: paginas[url])
        self.assertTrue(r["ok"])
        self.assertEqual(r["url"], "https://b.org/2")

    def test_busca_vazia_e_erro_exato(self):
        r = p.pesquisar_com_fonte("bitcoin halving",
                                  buscar=_buscar([], {"duckduckgo": "HTTP 429"}),
                                  abrir=lambda url: PAGINA_OK)
        self.assertFalse(r["ok"])
        self.assertIn("HTTP 429", r["erro"])

    def test_consulta_sem_palavra_util_nao_confere(self):
        r = p.pesquisar_com_fonte("de para", buscar=_buscar([]),
                                  abrir=lambda url: PAGINA_OK)
        self.assertFalse(r["ok"])
        self.assertIn("sem palavra util", r["erro"])


class TestFormatacao(unittest.TestCase):
    def test_comentario_mostra_url_trecho_hash(self):
        r = p.pesquisar_com_fonte(
            "bitcoin halving",
            buscar=_buscar([{"url": "https://exemplo.org/z", "titulo": "Z"}]),
            abrir=lambda url: PAGINA_OK)
        texto = p.formatar(r)
        self.assertIn("https://exemplo.org/z", texto)
        self.assertIn("sha256/16", texto)
        self.assertIn("dado externo", texto)


if __name__ == "__main__":
    unittest.main()

class TestFilaMotores(unittest.TestCase):
    def test_tavily_sem_chave_pula_com_motivo(self):
        itens,erro=p._buscar_tavily("selic hoje",3,env={})
        self.assertEqual(itens,[]);self.assertIn("sem chave",erro)
    def test_tavily_com_chave_env(self):
        def post(url,payload):
            self.assertEqual(payload["api_key"],"segredo-teste")
            return 200,'{"results":[{"title":"Selic","url":"https://exemplo.org/s","content":"selic"}]}',""
        itens,erro=p._buscar_tavily("selic hoje",3,http_post=post,env={"TAVILY_API_KEY":"segredo-teste"})
        self.assertEqual(erro,"");self.assertEqual(itens[0]["fonte"],"tavily")
    def test_google_news_rss(self):
        xml='<rss><channel><item><title>Selic cai</title><link>https://exemplo.org/n</link></item></channel></rss>'
        itens,erro=p._buscar_google_news("selic",3,http_get=lambda u:(200,xml,""))
        self.assertEqual(itens[0]["fonte"],"google-news")
    def test_mojeed_html(self):
        html='<h2><a href="https://exemplo.org/m">Titulo Mojeed</a></h2>'
        itens,erro=p._buscar_mojeed("selic",3,http_get=lambda u:(200,html,""))
        self.assertEqual(itens[0]["url"],"https://exemplo.org/m")
    def test_wikipedia_api(self):
        js='{"query":{"search":[{"title":"Taxa Selic","snippet":"selic"}]}}'
        itens,erro=p._buscar_wikipedia("selic",3,http_get=lambda u:(200,js,""))
        self.assertIn("pt.wikipedia.org/wiki/Taxa_Selic",itens[0]["url"])
    def test_searxng_sem_config_pula(self):
        itens,erro=p._buscar_searxng("selic",3,env={})
        self.assertIn("sem instancia",erro)
    def test_searxng_configurado(self):
        js='{"results":[{"title":"S","url":"https://exemplo.org/x","content":"selic"}]}'
        itens,erro=p._buscar_searxng("selic",3,http_get=lambda u:(200,js,""),env={"SEARXNG_URL":"https://searx.exemplo.org/"})
        self.assertEqual(itens[0]["fonte"],"searxng")
    def test_fila_falha_passa_proximo_com_motivo(self):
        # Mock da fila INTEIRA, DuckDuckGo incluido: sem mock do
        # _navegador, no repo/CI o DuckDuckGo real pode devolver itens
        # e parar a fila antes do google-news (teste nao deterministico,
        # dependia de rede/IP). Idem mojeed/wikipedia/searxng/ddg-api.
        class _Nav:
            @staticmethod
            def buscar_multi_motor(consulta, limite=5, fontes=None):
                return {"termo": consulta, "resultados": [],
                        "erros": {"duckduckgo": "sem itens"},
                        "fontes": {"duckduckgo": {"ok": False,
                                                  "n_resultados": 0}}}
        _nomes = ("_navegador", "_buscar_tavily", "_buscar_bing_rss",
                  "_buscar_bing_html", "_buscar_google_news",
                  "_buscar_mojeed", "_buscar_wikipedia", "_buscar_searxng",
                  "_buscar_ddg_api")
        orig = {n: getattr(p, n) for n in _nomes}
        p._navegador = lambda: _Nav
        p._buscar_tavily = lambda c, l: ([], "sem chave configurada")
        p._buscar_bing_rss = lambda c, l: ([], "HTTP 403")
        p._buscar_bing_html = lambda c, l: ([], "sem itens")
        p._buscar_google_news = lambda c, l: ([{"titulo": "N", "url": "https://exemplo.org/n", "fonte": "google-news"}], "")
        p._buscar_mojeed = lambda c, l: ([], "sem itens")
        p._buscar_wikipedia = lambda c, l: ([], "sem itens")
        p._buscar_searxng = lambda c, l: ([], "sem instancia configurada")
        p._buscar_ddg_api = lambda c, l: ([], "sem itens")
        try:
            r = p._buscar_padrao("selic hoje", 3)
        finally:
            for n, fn in orig.items():
                setattr(p, n, fn)
        self.assertEqual(r["resultados"][0]["fonte"], "google-news")
        self.assertIn("tavily", r["erros"])
        self.assertIn("duckduckgo", r["erros"])
        self.assertIn("bing-rss", r["erros"])
        self.assertFalse(r["fontes"]["duckduckgo"]["ok"])
        self.assertTrue(r["fontes"]["google-news"]["ok"])

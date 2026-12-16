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


_MOTORES=("_buscar_ddg_lite","_buscar_brave","_buscar_bing_html","_buscar_yahoo","_buscar_bing_rss","_buscar_google_news_rss","_buscar_mojeek","_buscar_wikipedia","_buscar_searxng","_buscar_gdelt","_buscar_ddg_api")
def _vazios():
    antigos={n:getattr(p,n) for n in _MOTORES}
    for n in _MOTORES: setattr(p,n,lambda c,l: ([],"sem itens"))
    return antigos
def _restaura(antigos):
    for n,f in antigos.items(): setattr(p,n,f)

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

    def test_verbo_antes_com_pesquisa_sobre(self):
        corpo = "Zeus, faça uma pesquisa sobre a taxa selic hoje"
        self.assertEqual(p.consulta_do_pedido(corpo), "a taxa selic hoje")

    def test_verbo_antes_com_adjetivo_corta_o_adjetivo(self):
        corpo = "preciso de uma pesquisa confiável do dólar hoje"
        self.assertEqual(p.consulta_do_pedido(corpo), "do dólar hoje")

    def test_pesquise_no_google_por_corta_buscador(self):
        corpo = "Zeus, pesquise no Google por taxa selic hoje"
        self.assertEqual(p.consulta_do_pedido(corpo), "taxa selic hoje")

    def test_pesquise_na_web_dois_pontos_corta_buscador(self):
        corpo = "Zeus, pesquise na web: taxa selic hoje"
        self.assertEqual(p.consulta_do_pedido(corpo), "taxa selic hoje")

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
        antigo_nav, antigo_bing, antigo_api = (
            p._navegador, p._buscar_bing_rss, p._buscar_ddg_api)
        p._navegador = lambda: _Nav
        _novos = {}
        for _n in ("_buscar_tavily", "_buscar_ddg_lite",
                   "_buscar_bing_html",
                   "_buscar_google_news_rss", "_buscar_mojeek",
                   "_buscar_wikipedia", "_buscar_searxng",
                   "_buscar_gdelt"):
            _novos[_n] = getattr(p, _n)
            setattr(p, _n, lambda c, l, _n=_n: (
                ordem.append(_n[8:]), ([], "sem itens"))[1])

        def _bing(consulta, limite):
            ordem.append("bing-rss")
            return [], "HTTP 500"

        def _ddg_api(consulta, limite):
            ordem.append("ddg-api")
            return ([{"titulo": "Selic Hoje",
                      "url": "https://exemplo.com/selic",
                      "descricao": "selic", "fonte": "ddg-api"}], "")

        p._buscar_bing_rss = _bing
        p._buscar_ddg_api = _ddg_api
        try:
            achado = p._buscar_padrao("selic hoje", 3)
        finally:
            p._navegador = antigo_nav
            p._buscar_bing_rss = antigo_bing
            p._buscar_ddg_api = antigo_api
            for _n, _fn in _novos.items():
                setattr(p, _n, _fn)
        self.assertEqual(ordem, ["tavily", "ddg_lite", "bing_html",
                                 "bing-rss",
                                 "google_news_rss", "mojeek",
                                 "wikipedia", "searxng", "gdelt",
                                 "ddg-api"])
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
        _ant=_vazios()
        antigo_nav, antigo_bing = p._navegador, p._buscar_bing_rss
        _ant_tav, _ant_lite = p._buscar_tavily, p._buscar_ddg_lite
        p._navegador = lambda: _Nav
        p._buscar_tavily = lambda c, l: ([], "HTTP 432 limite do plano")
        p._buscar_ddg_lite = lambda c, l: ([], "anti-bot HTTP 202")
        p._buscar_bing_rss = lambda consulta, limite: ([
            {"titulo": "Selic Hoje", "url": "https://exemplo.com/selic",
             "descricao": "selic", "fonte": "bing-rss"}], "")
        try:
            achado = p._buscar_padrao("selic hoje", 3)
        finally:
            p._navegador, p._buscar_bing_rss = antigo_nav, antigo_bing
            p._buscar_tavily, p._buscar_ddg_lite = _ant_tav, _ant_lite
            _restaura(_ant)
        self.assertEqual(len(achado["resultados"]), 1)
        self.assertEqual(achado["resultados"][0]["fonte"], "bing-rss")
        self.assertEqual(achado["erros"]["tavily"],
                         "HTTP 432 limite do plano")

    def test_tavily_com_chave_monta_itens(self):
        import json
        corpo = json.dumps({"results": [{
            "title": "Selic Hoje",
            "url": "https://exemplo.com/selic",
            "content": "Selic em 13,75% ao ano"}]})
        itens, erro = p._buscar_tavily(
            "selic hoje", 3, chave="chave-teste",
            http_get=lambda url: (200, corpo))
        self.assertEqual(erro, "")
        self.assertEqual(len(itens), 1)
        self.assertEqual(itens[0]["fonte"], "tavily")
        self.assertEqual(itens[0]["url"], "https://exemplo.com/selic")
        self.assertEqual(itens[0]["titulo"], "Selic Hoje")
        self.assertIn("13,75", itens[0]["descricao"])

    def test_tavily_sem_chave_devolve_sem_chave(self):
        def _get(url):
            raise AssertionError("nao devia chamar rede sem chave")
        itens, erro = p._buscar_tavily("selic hoje", 3,
                                       http_get=_get, chave="")
        self.assertEqual(itens, [])
        self.assertEqual(erro, "sem chave")

    def test_tavily_http_429_devolve_erro_sem_vazar_chave(self):
        itens, erro = p._buscar_tavily(
            "selic hoje", 3, chave="segredo-teste",
            http_get=lambda url: (429, ""))
        self.assertEqual(itens, [])
        self.assertEqual(erro, "HTTP 429")
        self.assertNotIn("segredo-teste", erro)

    def test_fila_tavily_com_item_vence_e_para(self):
        class _Nav:
            @staticmethod
            def buscar_multi_motor(consulta, limite=5, fontes=None):
                return {"resultados":[],"fontes":{},"erros":{}}
        _ant=_vazios()
        antigo = (p._navegador, p._buscar_tavily, p._buscar_bing_rss,
                  p._buscar_ddg_api, p._buscar_google_news_rss)
        p._navegador = lambda: _Nav
        p._buscar_tavily = lambda c, l: ([{
            "titulo": "Selic hoje", "url": "https://exemplo.com/selic",
            "descricao": "selic hoje", "fonte": "tavily"}], "")
        p._buscar_bing_rss = lambda c, l: ([], "nao devia")
        p._buscar_ddg_api = lambda c, l: ([], "nao devia")
        p._buscar_google_news_rss = lambda c, l: ([], "nao devia")
        try:
            achado = p._buscar_padrao("selic hoje", 3)
        finally:
            (p._navegador, p._buscar_tavily, p._buscar_bing_rss,
             p._buscar_ddg_api, p._buscar_google_news_rss) = antigo
            _restaura(_ant)
        self.assertEqual(achado["resultados"][0]["fonte"], "tavily")
        self.assertEqual(list(achado["fontes"])[0], "tavily")

    def test_fila_tavily_falhando_cai_no_duckduckgo(self):
        class _Nav:
            @staticmethod
            def buscar_multi_motor(consulta, limite=5, fontes=None):
                return {"termo": consulta,
                        "resultados": [{"titulo": "DDG",
                                        "url": "https://exemplo.com/ddg",
                                        "descricao": "ddg",
                                        "fonte": "duckduckgo"}],
                        "fontes": {"duckduckgo": {"ok": True,
                                                  "n_resultados": 1}},
                        "erros": {}}
        _ant=_vazios()
        antigo = (p._navegador, p._buscar_tavily)
        p._navegador = lambda: _Nav
        p._buscar_tavily = lambda c, l: ([], "sem chave")
        try:
            achado = p._buscar_padrao("selic hoje", 3)
        finally:
            p._navegador, p._buscar_tavily = antigo
            _restaura(_ant)
        self.assertEqual(len(achado["resultados"]), 1)
        self.assertEqual(achado["resultados"][0]["fonte"], "duckduckgo")
        self.assertEqual(achado["erros"]["tavily"], "sem chave")
        self.assertFalse(achado["fontes"]["tavily"]["ok"])

    def test_fila_tudo_vazio_cai_no_google_news_com_motivos(self):
        class _Nav:
            @staticmethod
            def buscar_multi_motor(consulta, limite=5, fontes=None):
                return {"termo": consulta, "resultados": [], "erros": {},
                        "fontes": {"duckduckgo": {"ok": True,
                                                  "n_resultados": 0}}}
        _ant=_vazios()
        antigo = (p._navegador, p._buscar_tavily, p._buscar_bing_rss,
                  p._buscar_ddg_api, p._buscar_google_news_rss)
        p._navegador = lambda: _Nav
        p._buscar_tavily = lambda c, l: ([], "sem chave")
        _ant_lite = p._buscar_ddg_lite
        p._buscar_ddg_lite = lambda c, l: ([], "anti-bot HTTP 202")
        p._buscar_bing_rss = lambda c, l: ([], "HTTP 500")
        p._buscar_ddg_api = lambda c, l: ([], "json invalido")
        p._buscar_google_news_rss = lambda c, l: ([{
            "titulo": "Selic", "url": "https://news.exemplo.com/selic",
            "descricao": "hoje", "fonte": "google-news-rss"}], "")
        try:
            achado = p._buscar_padrao("selic hoje", 3)
        finally:
            (p._navegador, p._buscar_tavily, p._buscar_bing_rss,
             p._buscar_ddg_api, p._buscar_google_news_rss) = antigo
            p._buscar_ddg_lite = _ant_lite
            _restaura(_ant)
        self.assertEqual(achado["resultados"][0]["fonte"],
                         "google-news-rss")
        self.assertEqual(achado["erros"]["tavily"], "sem chave")
        self.assertEqual(achado["erros"]["duckduckgo"], "sem itens")
        self.assertEqual(achado["erros"]["bing-rss"], "HTTP 500")
        self.assertEqual(achado["erros"]["ddg-lite"],
                         "anti-bot HTTP 202")
        for nome in ("tavily", "duckduckgo", "ddg-lite", "bing-rss",
                     "google-news-rss"):
            self.assertIn(nome, achado["fontes"])

    def test_google_news_rss_le_item(self):
        xml = ("<?xml version=\"1.0\"?><rss><channel><item>"
               "<title>Selic hoje - Noticias</title>"
               "<link>https://news.exemplo.com/selic</link>"
               "<pubDate>Mon, 16 Dec 2026 10:00:00 GMT</pubDate>"
               "</item></channel></rss>")
        vistas = []

        def _get(url):
            vistas.append(url)
            return 200, xml

        itens, erro = p._buscar_google_news_rss("selic hoje", 3,
                                                http_get=_get)
        self.assertEqual(erro, "")
        self.assertEqual(len(itens), 1)
        self.assertEqual(itens[0]["fonte"], "google-news-rss")
        self.assertEqual(itens[0]["url"], "https://news.exemplo.com/selic")
        self.assertIn("Selic hoje", itens[0]["titulo"])
        self.assertIn("news.google.com/rss/search", vistas[0])
        self.assertIn("hl=pt-BR", vistas[0])

    def test_google_news_rss_xml_invalido(self):
        itens, erro = p._buscar_google_news_rss(
            "selic hoje", 3, http_get=lambda url: (200, "<html"))
        self.assertEqual(itens, [])
        self.assertEqual(erro, "xml invalido")

    def test_navegador_importa_no_formato_pacote(self):
        nav = p._navegador()
        self.assertTrue(callable(getattr(nav, "buscar_multi_motor", None)))
        self.assertTrue(callable(getattr(nav, "abrir_pagina_segura", None)))


class TestFonteFix(unittest.TestCase):
    def test_abrir_direto_extrai_texto(self):
        antigo=p._http_texto_final
        p._http_texto_final=lambda u,timeout=12:(200,"<html><head><title>Selic Hoje Titulo</title></head><body><nav>menu selic</nav><p>A taxa selic hoje esta em 13,75% ao ano no Brasil, segundo a fonte oficial consultada nesta pagina de economia.</p></body></html>","https://exemplo.com/selic")
        try: r=p._abrir_direto("https://exemplo.com/selic")
        finally: p._http_texto_final=antigo
        self.assertTrue(r["ok"]); self.assertIn("13,75",r["texto"])
        self.assertNotIn("Titulo",r["texto"]); self.assertNotIn("menu",r["texto"])
        self.assertEqual(r["origem_texto"],"corpo_pagina")
    def test_segundo_motor_confere_quando_primeiro_redirect(self):
        def buscar(c,l): return {"resultados":[
            {"titulo":"Selic hoje","url":"https://news.google.com/rss/articles/x","descricao":"selic hoje","fonte":"google-news-rss"},
            {"titulo":"Selic hoje","url":"https://exemplo.com/selic","descricao":"selic hoje","fonte":"bing-rss"}],"erros":{},"fontes":{}}
        def abrir(u):
            if "google" in u: return {"ok":True,"titulo":"Redirect","texto":"pagina de redirecionamento sem a palavra procurada aqui mesmo"}
            return {"ok":True,"titulo":"Selic Hoje","texto":"A taxa selic hoje esta em 13,75% ao ano."}
        r=p.pesquisar_com_fonte("taxa selic hoje",buscar=buscar,abrir=abrir)
        self.assertTrue(r["ok"],r); self.assertTrue(r["sha256"]); self.assertIn("selic",r["trecho"].lower())

    def test_titulo_do_indice_nao_confere_sem_corpo(self):
        def buscar(c,l): return {"resultados":[
            {"titulo":"Banco Central decide hoje sobre nova reducao da taxa Selic","url":"https://news.google.com/rss/articles/x","descricao":"taxa selic hoje","fonte":"google-news-rss"},
            {"titulo":"Selic","url":"https://exemplo.com/selic","descricao":"selic","fonte":"bing-rss"}],"erros":{},"fontes":{}}
        def abrir(u):
            if "google" in u: return {"ok":True,"titulo":"Banco Central decide hoje sobre nova reducao da taxa Selic","texto":"Banco Central decide hoje sobre nova reducao da taxa Selic.","url_final":u}
            return {"ok":True,"titulo":"Selic","texto":"O comite manteve a taxa selic hoje em 13,75% ao ano, segundo comunicado oficial publicado apos a reuniao.","url_final":u}
        r=p.pesquisar_com_fonte("taxa selic hoje",buscar=buscar,abrir=abrir)
        self.assertTrue(r["ok"],r); self.assertEqual(r["url"],"https://exemplo.com/selic")
        self.assertIn("13,75",r["trecho"]); self.assertEqual(r["origem_trecho"],"corpo_pagina")
    def test_so_titulo_reprova(self):
        r=p.pesquisar_com_fonte("taxa selic hoje",
            buscar=_buscar([{"url":"https://exemplo.com/a","titulo":"Taxa selic hoje em debate","descricao":"taxa selic hoje"}]),
            abrir=lambda u:{"ok":True,"titulo":"Taxa selic hoje em debate","texto":"Taxa selic hoje em debate.","url_final":u})
        self.assertFalse(r["ok"]); self.assertIn("so titulo",r["tentativas"][0]["motivo"])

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


class TestMotoresItem9(unittest.TestCase):
    def test_tavily_432_limite_do_plano_sem_vazar_chave(self):
        itens, erro = p._buscar_tavily(
            "selic hoje", 3, chave="segredo-teste",
            http_get=lambda url: (432, ""))
        self.assertEqual(itens, [])
        self.assertEqual(erro, "HTTP 432 limite do plano")
        self.assertNotIn("segredo-teste", erro)

    def test_ddg_lite_desfaz_uddg(self):
        html = ("<a rel='nofollow' href='//duckduckgo.com/l/?uddg="
                "https%3A%2F%2Fexemplo.org%2Fselic&amp;rut=x' "
                "class='result-link'>Selic Hoje</a>")
        # href com aspas simples nao e o formato servido; usa duplas:
        html = html.replace("'", '"')
        itens, erro = p._buscar_ddg_lite(
            "selic hoje", 3, http_get=lambda url: (200, html))
        self.assertEqual(erro, "")
        self.assertEqual(itens[0]["url"], "https://exemplo.org/selic")
        self.assertEqual(itens[0]["fonte"], "ddg-lite")

    def test_ddg_lite_202_e_anti_bot_nomeado(self):
        itens, erro = p._buscar_ddg_lite(
            "selic", 3, http_get=lambda url: (202, "<html>"))
        self.assertEqual((itens, erro), ([], "anti-bot HTTP 202"))

    def test_mojeek_dominio_certo_e_captcha_nomeado(self):
        vistas = []
        def _get(url):
            vistas.append(url)
            return 200, "<html>captcha</html>"
        itens, erro = p._buscar_mojeek("selic", 3, http_get=_get)
        self.assertIn("www.mojeek.com/search", vistas[0])
        self.assertEqual((itens, erro), ([], "captcha"))

    def test_wikipedia_api(self):
        js = '{"query":{"search":[{"title":"Taxa Selic","snippet":"selic"}]}}'
        itens, erro = p._buscar_wikipedia(
            "selic", 3, http_get=lambda url: (200, js))
        self.assertEqual(erro, "")
        self.assertIn("pt.wikipedia.org/wiki/Taxa_Selic", itens[0]["url"])

    def test_searxng_sem_config_pula_com_motivo(self):
        itens, erro = p._buscar_searxng("selic", 3, env={})
        self.assertEqual(itens, [])
        self.assertIn("sem instancia", erro)

    def test_gdelt_artigos(self):
        js = ('{"articles":[{"title":"Selic hoje","url":'
              '"https://exemplo.org/n","domain":"exemplo.org"}]}')
        itens, erro = p._buscar_gdelt(
            "selic", 3, http_get=lambda url: (200, js))
        self.assertEqual(itens[0]["fonte"], "gdelt")
        self.assertEqual(erro, "")

    def test_ua_identificado_sem_fingir_navegador(self):
        self.assertIn("ZeusPesquisa", p.UA_IDENTIFICADO)
        self.assertNotIn("Mozilla", p.UA_IDENTIFICADO)

class TestGoogleRedirectPulado(unittest.TestCase):
    def test_google_primeiro_mas_direto_corpo_vence_sem_abrir_google(self):
        resultados=[
            {"titulo":"Taxa selic hoje banco central decide","url":"https://news.google.com/rss/articles/x","descricao":"taxa selic hoje","fonte":"google-news-rss"},
            {"titulo":"Selic","url":"https://exemplo.org/selic","descricao":"selic","fonte":"bing-rss"}]
        abertas=[]
        def abrir(u):
            abertas.append(u)
            return {"ok":True,"titulo":"Selic","texto":"Hoje a taxa Selic esta em 13,75% ao ano segundo a pagina consultada.","url_final":u,"origem_texto":"corpo_pagina"}
        r=p.pesquisar_com_fonte("taxa selic hoje",buscar=_buscar(resultados),abrir=abrir)
        self.assertTrue(r["ok"]); self.assertEqual(abertas,["https://exemplo.org/selic"])
        self.assertEqual(r["origem_trecho"],"corpo_pagina"); self.assertIn("13,75",r["trecho"])

class TestTrechoValorItem9(unittest.TestCase):
    def test_hoje_sem_numero_nao_confere_e_tenta_proximo(self):
        resultados=[
            {"titulo":"Taxa Selic","url":"https://pt.wikipedia.org/wiki/Taxa_Selic","descricao":"selic","fonte":"wikipedia"},
            {"titulo":"Selic","url":"https://exemplo.org/selic","descricao":"selic","fonte":"bing-rss"}]
        def abrir(u):
            texto=("Taxa Selic hoje (valida para o mes atual). " if "wikipedia" in u
                   else "Hoje a taxa Selic esta em 13,75% ao ano segundo a pagina consultada.")
            return {"ok":True,"titulo":"Selic","texto":texto,"url_final":u,"origem_texto":"corpo_pagina"}
        r=p.pesquisar_com_fonte("taxa selic hoje",buscar=_buscar(resultados),abrir=abrir)
        self.assertTrue(r["ok"]); self.assertEqual(r["url"],"https://exemplo.org/selic")
        self.assertIn("13,75",r["trecho"])
        self.assertIn("sem valor/data",r["tentativas"][0]["motivo"])
        self.assertIn("origem_trecho: corpo_pagina",p.formatar(r))

    def test_links_externos_fora_do_corpo(self):
        html=("<html><head><title>Taxa Selic</title></head><body>"
              "<p>A taxa Selic e a taxa basica de juros da economia brasileira, "
              "instrumento de politica monetaria do Banco Central.</p>"
              "<h2>Ligações externas</h2><ul><li>Taxa Selic hoje "
              "(válida para o mês atual).</li></ul></body></html>")
        orig=p._http_texto_final
        p._http_texto_final=lambda url,timeout=12:(200,html,url)
        try:
            r=p._abrir_direto("https://pt.wikipedia.org/wiki/Taxa_Selic")
        finally:
            p._http_texto_final=orig
        self.assertTrue(r["ok"]); self.assertNotIn("válida para",r["texto"])

class TestValorRealItem9(unittest.TestCase):
    def test_horario_20h00_sem_taxa_nao_confere(self):
        resultados=[
            {"titulo":"Taxa Selic","url":"https://pt.wikipedia.org/wiki/Taxa_Selic","descricao":"selic","fonte":"wikipedia"},
            {"titulo":"Selic","url":"https://exemplo.org/selic","descricao":"selic","fonte":"bing-rss"}]
        def abrir(u):
            texto=("Esta sera a taxa media Selic do dia, divulgada pelo Copom "
                   "por volta das 20h00 do mesmo dia, segundo a pagina."
                   if "wikipedia" in u else
                   "Hoje a taxa Selic esta em 13,75% ao ano segundo a fonte.")
            return {"ok":True,"titulo":"Selic","texto":texto,"url_final":u,
                    "origem_texto":"corpo_pagina"}
        r=p.pesquisar_com_fonte("taxa selic hoje",buscar=_buscar(resultados),abrir=abrir)
        self.assertTrue(r["ok"]); self.assertEqual(r["url"],"https://exemplo.org/selic")
        self.assertIn("13,75%",r["trecho"])
        self.assertIn("sem valor/data",r["tentativas"][0]["motivo"])

    def test_valor_real_formatos(self):
        self.assertTrue(p._trecho_tem_valor("Selic em 13,75% ao ano"))
        self.assertTrue(p._trecho_tem_valor("indice em 1.234,56 pontos"))
        self.assertTrue(p._trecho_tem_valor("divulgado em 16/12/2026"))
        self.assertFalse(p._trecho_tem_valor("divulgada as 20h00 do dia"))
        self.assertFalse(p._trecho_tem_valor("reuniao de 2026 do Copom"))

class TestValorSemanticoItem9(unittest.TestCase):
    def test_100pct_da_selic_nao_e_valor_e_tenta_proximo(self):
        resultados=[
            {"titulo":"Tesouro Reserva","url":"https://pt.wikipedia.org/wiki/Tesouro_Reserva","descricao":"selic","fonte":"wikipedia"},
            {"titulo":"Selic","url":"https://exemplo.org/selic","descricao":"selic","fonte":"bing-rss"}]
        def abrir(u):
            texto=("O titulo tem rentabilidade de 100% da taxa Selic, "
                   "acompanhando a taxa basica de juros do pais."
                   if "wikipedia" in u else
                   "Hoje a taxa Selic esta em 13,75% ao ano segundo a fonte.")
            return {"ok":True,"titulo":"Selic","texto":texto,"url_final":u,
                    "origem_texto":"corpo_pagina"}
        r=p.pesquisar_com_fonte("taxa selic hoje",buscar=_buscar(resultados),abrir=abrir)
        self.assertTrue(r["ok"]); self.assertEqual(r["url"],"https://exemplo.org/selic")
        self.assertIn("13,75%",r["trecho"])
        self.assertIn("sem valor/data",r["tentativas"][0]["motivo"])

    def test_percentual_relativo_rejeitado_valor_real_passa(self):
        pal=["taxa","selic","hoje"]
        self.assertFalse(p._trecho_tem_valor(
            "rentabilidade de 100% da taxa Selic",pal))
        self.assertFalse(p._trecho_tem_valor("rende 110% do CDI hoje",pal))
        self.assertTrue(p._trecho_tem_valor(
            "Hoje a taxa Selic esta em 13,75% ao ano",pal))
        self.assertTrue(p._trecho_tem_valor("Selic hoje: 13,75%",pal))
        self.assertFalse(p._trecho_tem_valor(
            "A taxa de desemprego caiu para 5,6% hoje",pal))

class TestTemporalItem9(unittest.TestCase):
    def test_crise_2014_reprova_e_tenta_proximo_atual(self):
        resultados=[
            {"titulo":"Crise economica de 2014","url":"https://exemplo.org/crise-2014","descricao":"selic","fonte":"wikipedia"},
            {"titulo":"Selic","url":"https://exemplo.org/selic","descricao":"selic","fonte":"bing-rss"}]
        def abrir(u):
            if "crise" in u:
                return {"ok":True,"titulo":"Crise economica de 2014",
                        "texto":("Na crise de 2014, a taxa Selic chegou a "
                                 "14,25% ao ano para conter a inflacao do pais."),
                        "url_final":u,"origem_texto":"corpo_pagina"}
            return {"ok":True,"titulo":"Selic",
                    "texto":"Hoje a taxa Selic esta em 15,00% ao ano segundo a fonte.",
                    "url_final":u,"origem_texto":"corpo_pagina"}
        r=p.pesquisar_com_fonte("taxa selic hoje",buscar=_buscar(resultados),abrir=abrir)
        self.assertTrue(r["ok"]); self.assertEqual(r["url"],"https://exemplo.org/selic")
        self.assertIn("15,00%",r["trecho"])
        self.assertIn("historico",r["tentativas"][0]["motivo"])

    def test_atualidade_marcador_data_pagina_e_sem(self):
        from datetime import date
        hoje=date(2026,12,16)
        f=p._motivo_sem_atualidade
        # Historico: ano antigo sem marcador atual antes.
        self.assertIn("historico",f(
            "Em 2015 a taxa Selic era de 14,25% ao ano.",hoje=hoje))
        self.assertIn("historic",f(
            "A taxa Selic era de 14,25% ao ano naquela epoca de crise.",
            titulo="Crise de 2014",url="https://exemplo.org/crise-2014",
            hoje=hoje))
        # Sem atualidade nenhuma: valor neutro nao prova hoje.
        self.assertIn("sem atualidade",f(
            "A taxa Selic esta em 15,00% ao ano.",hoje=hoje))
        # Marcador atual, data recente e comparativo passam.
        self.assertIsNone(f("Hoje a taxa Selic esta em 15,00% ao ano.",
                            hoje=hoje))
        self.assertIsNone(f(
            "A taxa Selic foi mantida em 15,00% em 10/12/2026.",hoje=hoje))
        self.assertIsNone(f(
            "Hoje a taxa Selic esta em 15,00%, maior nivel desde 2016.",
            hoje=hoje))
        # Pagina atual: titulo de hoje ou atualizado em data recente.
        self.assertIsNone(f("A taxa Selic esta em 15,00% ao ano.",
                            titulo="Selic hoje",hoje=hoje))
        self.assertIsNone(f(
            "A taxa Selic esta em 15,00% ao ano.",
            texto_pagina="Pagina atualizada em 16/12/2026 com os dados.",
            hoje=hoje))


class TestValorAtualPR451(unittest.TestCase):
    def _pagina(self, texto, titulo="Taxa Selic hoje"):
        return lambda u: {"ok": True, "titulo": titulo, "texto": texto,
                          "url_final": u, "origem_texto": "corpo_pagina"}

    def test_frase_densa_sem_valor_nao_vence_valor_no_corpo(self):
        # PR #451: "Taxa Selic hoje" curto vencia a frase com valor.
        texto = ("Taxa Selic hoje. O comite decidiu manter a taxa Selic "
                 "em 13,75% ao ano na reuniao de hoje, segundo o BCB. "
                 "Outros indicadores seguem em observacao pelo mercado.")
        resultados = [{"titulo": "Taxa Selic hoje",
                       "url": "https://exemplo.org/selic",
                       "descricao": "selic", "fonte": "ddg-lite"}]
        r = p.pesquisar_com_fonte("taxa selic hoje",
                                  buscar=_buscar(resultados),
                                  abrir=self._pagina(texto))
        self.assertTrue(r["ok"], r["erro"])
        self.assertIn("13,75%", r["trecho"])

    def test_valor_em_celula_vizinha_tabela(self):
        texto = ("Indicadores atualizados hoje pelo Banco Central. "
                 "Taxa Selic (meta) 13,75% ao ano vigente. "
                 "CDI acompanha a taxa basica de juros do pais.")
        resultados = [{"titulo": "Indicadores",
                       "url": "https://www.bcb.gov.br/indicadores",
                       "descricao": "selic", "fonte": "bing-rss"}]
        r = p.pesquisar_com_fonte("taxa selic hoje",
                                  buscar=_buscar(resultados),
                                  abrir=self._pagina(texto, "Indicadores"))
        self.assertTrue(r["ok"], r["erro"])
        self.assertIn("13,75%", r["trecho"])

    def test_sem_valor_atual_continua_reprovando(self):
        # Sem afrouxar: 100% da Selic e historico seguem fora.
        texto = ("Taxa Selic hoje. O CDB rende 100% da taxa Selic "
                 "para o investidor. Em 2014 a Selic era 14,25% ao ano.")
        resultados = [{"titulo": "Taxa Selic hoje",
                       "url": "https://exemplo.org/cdb",
                       "descricao": "selic", "fonte": "ddg-lite"}]
        r = p.pesquisar_com_fonte("taxa selic hoje",
                                  buscar=_buscar(resultados),
                                  abrir=self._pagina(texto))
        self.assertFalse(r["ok"])

    def test_rank_oficial_e_com_valor_primeiro(self):
        itens = [
            {"titulo": "Taxa Selic hoje", "url": "https://blog.exemplo/selic",
             "descricao": "taxa selic hoje", "fonte": "ddg-lite"},
            {"titulo": "Taxa Selic", "url": "https://www.bcb.gov.br/taxaselic",
             "descricao": "taxa selic 13,75% ao ano", "fonte": "bing-rss"}]
        # _buscar_padrao ranqueia; aqui prova a ordem via pesquisar:
        # oficial abre primeiro e confere, blog nem e tentado.
        def abrir(u):
            if "bcb" in u:
                return {"ok": True, "titulo": "Taxa Selic",
                        "texto": "Hoje a taxa Selic esta em 13,75% ao ano.",
                        "url_final": u, "origem_texto": "corpo_pagina"}
            raise AssertionError("blog nao devia abrir antes do BCB")
        ordenados = sorted(itens, key=lambda x: (
            0 if x["url"].split("/")[2].endswith(".gov.br") else 1))
        r = p.pesquisar_com_fonte("taxa selic hoje",
                                  buscar=_buscar(ordenados), abrir=abrir)
        self.assertTrue(r["ok"], r["erro"])
        self.assertIn("bcb.gov.br", r["url"])


class TestAtualidadeNaoNumerica(unittest.TestCase):
    def test_fato_atual_de_cargo_sem_numero_confere(self):
        resultados = [{
            "titulo": "Presidente atual do Brasil",
            "url": "https://exemplo.org/presidente-brasil",
            "descricao": "presidente Brasil", "fonte": "ddg-lite"}]
        texto = ("O presidente atual do Brasil é Joana Silva, que lidera "
                 "o governo federal e representa o pais em reunioes "
                 "internacionais.")
        r = p.pesquisar_com_fonte(
            "quem e o presidente atual do Brasil",
            buscar=_buscar(resultados),
            abrir=lambda u: {"ok": True, "titulo": resultados[0]["titulo"],
                             "texto": texto, "url_final": u,
                             "origem_texto": "corpo_pagina"})
        self.assertTrue(r["ok"], r["erro"])
        self.assertIn("Joana Silva", r["trecho"])
        self.assertEqual(r["origem_trecho"], "corpo_pagina")

    def test_rejeita_trecho_constitucional_atual_sem_responder_quem(self):
        # Repro local: o indice encontrou uma pagina presidencial, mas a
        # janela citava apenas a Constituicao atual e Brasil, sem o cargo.
        resultados = [{
            "titulo": "Presidente do Brasil",
            "url": "https://exemplo.org/presidente-brasil",
            "descricao": "presidente Brasil", "fonte": "wikipedia"}]
        texto = ("[ 7 ] A atual Constituição de 1988 havia fixado inicialmente "
                 "mandato de cinco anos sem reeleição. As anteriores "
                 "constituições do Brasil (1891, 1934, 1937, 1946 e 1967) "
                 "fixaram mandatos de quatro, cinco e seis anos.")
        r = p.pesquisar_com_fonte(
            "Quem é o presidente atual do Brasil?",
            buscar=_buscar(resultados),
            abrir=lambda u: {"ok": True, "titulo": resultados[0]["titulo"],
                             "texto": texto, "url_final": u,
                             "origem_texto": "corpo_pagina"})
        self.assertFalse(r["ok"], r)
        self.assertFalse(p._trecho_tem_valor(
            texto, p.palavras_chave("Quem é o presidente atual do Brasil?")))

    def test_rejeita_trecho_vice_presidencia_com_atual_constituicao(self):
        # Reproduz o segundo falso positivo visto ao refazer a busca live:
        # topico coincidente, mas a atualidade se refere a Constituicao.
        resultados = [{
            "titulo": "Vice-presidente do Brasil",
            "url": "https://exemplo.org/vice-presidente-brasil",
            "descricao": "vice-presidente Brasil", "fonte": "wikipedia"}]
        texto = ("O mandato do vice-presidente da República do Brasil é de "
                 "quatro anos com direito a reeleição consecutiva, caso seja "
                 "escolhido novamente pelo presidente. A atual Constituição "
                 "de 1988 havia fixado inicialmente mandato de cinco anos "
                 "sem reeleição.")
        r = p.pesquisar_com_fonte(
            "Quem é o presidente atual do Brasil?",
            buscar=_buscar(resultados),
            abrir=lambda u: {"ok": True, "titulo": resultados[0]["titulo"],
                             "texto": texto, "url_final": u,
                             "origem_texto": "corpo_pagina"})
        self.assertFalse(r["ok"], r)

    def test_rejeita_nome_no_menu_sem_relacao_de_resposta(self):
        resultados = [{
            "titulo": "Lula é reeleito presidente do Brasil",
            "url": "https://exemplo.org/noticia-presidente",
            "descricao": "presidente Brasil 2026", "fonte": "ddg-lite"}]
        texto = ("Edição: Carolina Pimentel eleições 2026 presidente do Brasil "
                 "Lula Multimídia Compartilhe essa notícia Destaques.")
        r = p.pesquisar_com_fonte(
            "Quem é o presidente atual do Brasil?",
            buscar=_buscar(resultados),
            abrir=lambda u: {"ok": True, "titulo": resultados[0]["titulo"],
                             "texto": texto, "url_final": u,
                             "origem_texto": "corpo_pagina"})
        self.assertFalse(r["ok"], r)

    def test_query_temporal_ingles_e_resposta_textual_valida(self):
        resultados = [{
            "titulo": "Current president of Brazil",
            "url": "https://exemplo.org/current-president-brazil",
            "descricao": "Brazil president", "fonte": "ddg-lite"}]
        texto = ("Brazil's current president is Luiz Inacio Lula da Silva, "
                 "who leads the federal government and represents the "
                 "country at international meetings.")
        r = p.pesquisar_com_fonte(
            "Who is the current president of Brazil?",
            buscar=_buscar(resultados),
            abrir=lambda u: {"ok": True, "titulo": resultados[0]["titulo"],
                             "texto": texto, "url_final": u,
                             "origem_texto": "corpo_pagina"})
        self.assertTrue(r["ok"], r["erro"])
        self.assertIn("current president", p.normalizar(r["trecho"]))

    def test_resposta_historica_nao_passar_sem_marcador_atual(self):
        resultados = [{
            "titulo": "Presidente do Brasil",
            "url": "https://exemplo.org/presidente-brasil",
            "descricao": "presidente Brasil", "fonte": "ddg-lite"}]
        texto = ("Entre 2019 e 2022, o presidente do Brasil foi Joao "
                 "Silva, que liderou o governo federal durante aquele "
                 "periodo historico.")
        r = p.pesquisar_com_fonte(
            "quem e o presidente atual do Brasil",
            buscar=_buscar(resultados),
            abrir=lambda u: {"ok": True, "titulo": resultados[0]["titulo"],
                             "texto": texto, "url_final": u,
                             "origem_texto": "corpo_pagina"})
        self.assertFalse(r["ok"])
        self.assertIn("historico", r["tentativas"][0]["motivo"])


class TestSondaPos452(unittest.TestCase):
    """Sonda 7777030322: 12 fontes, nenhuma com valor atual.

    Pool real era Wikipedia tangencial (CDI 0,02767%, Tesouro
    Reserva 100% da Selic, crise 2014) + redirect Google News,
    porque o Bing RSS sem locale responde 'taxa' de biologia.
    E a janela +-150 do percentual tinha 302-307 chars > 300,
    sempre descartada. Gates intactos.
    """

    def test_bing_html_decodifica_ck_a_e_le_descricao(self):
        import base64
        destino = "https://www.taxadejuros.com.br/selic-hoje/"
        u = "a1" + base64.urlsafe_b64encode(
            destino.encode()).decode().rstrip("=")
        html = (
            '<li class="b_algo"><h2><a href="https://www.bing.com'
            '/ck/a?!&amp;u=%s&amp;ntb=1">Selic hoje: 13,75%% ao ano'
            '</a></h2><div class="b_caption"><p>A taxa Selic hoje '
            'e 13,75%% ao ano.</p></div></li>' % u)
        itens, erro = p._buscar_bing_html(
            "taxa selic hoje", 3, http_get=lambda url: (200, html))
        self.assertEqual(erro, "")
        self.assertEqual(itens[0]["url"], destino)
        self.assertEqual(itens[0]["fonte"], "bing-html")
        self.assertIn("13,75%", itens[0]["descricao"])

    def test_bing_html_erro_http_nao_levanta(self):
        itens, erro = p._buscar_bing_html(
            "taxa selic hoje", 3, http_get=lambda url: (403, ""))
        self.assertEqual(itens, [])
        self.assertEqual(erro, "HTTP 403")

    def test_janela_percentual_interior_nao_estoura_trecho(self):
        # Frase unica gigante (tabela sem ponto): so a janela ao
        # redor do % pode conferir, e ela tem que caber em 300.
        enchimento = "indicador economico brasileiro divulgado " * 8
        texto = (enchimento + "taxa Selic hoje 13,75% ao ano "
                 "vigente " + enchimento)
        par = p.trecho_valor_atual(
            texto, ["taxa", "selic", "hoje"], "Selic hoje",
            "https://exemplo.org/selic-hoje")
        self.assertIsNotNone(par)
        self.assertIn("13,75%", par[0])
        self.assertLessEqual(len(par[0]), p.TAM_TRECHO)

    def test_wikipedia_tangencial_continua_reprovando(self):
        # Sem afrouxar: CDI/Tesouro Reserva/crise 2014 da sonda
        # seguem sem conferir; quem passa e a fonte com valor atual.
        resultados = [
            {"titulo": "Tesouro Reserva",
             "url": "https://pt.wikipedia.org/wiki/Tesouro_Reserva",
             "descricao": "rentabilidade de 100% da taxa Selic",
             "fonte": "wikipedia"},
            {"titulo": "Selic hoje: 13,75% ao ano",
             "url": "https://exemplo.org/selic-hoje",
             "descricao": "taxa Selic hoje 13,75% ao ano",
             "fonte": "bing-html"}]
        textos = {
            "wikipedia": ("Tesouro Reserva com rentabilidade de "
                          "100% da taxa Selic para o investidor hoje."),
            "exemplo": ("A taxa Selic hoje e 13,75% ao ano, "
                        "definida pelo Copom do Banco Central.")}

        def abrir(u):
            chave = "wikipedia" if "wikipedia" in u else "exemplo"
            return {"ok": True, "titulo": "Selic hoje",
                    "texto": textos[chave], "url_final": u,
                    "origem_texto": "corpo_pagina"}
        r = p.pesquisar_com_fonte("taxa selic hoje",
                                  buscar=_buscar(resultados),
                                  abrir=abrir)
        self.assertTrue(r["ok"], r["erro"])
        self.assertIn("exemplo.org", r["url"])
        self.assertIn("13,75%", r["trecho"])


class TestSondaPos456(unittest.TestCase):
    """Sonda 7777864901: 6 fontes Google News, corpo curto 0/12.

    Pool so tinha Google News e a falha nao mostrava erro/n de cada
    motor: achado['erros']/['fontes'] era descartado quando havia
    resultados mas nenhum conferia. Diagnostico, gate intacto.
    """

    def test_falha_com_resultados_expoe_erro_e_n_por_motor(self):
        achado = {
            "resultados": [{"titulo": "Selic", "fonte": "google-news-rss",
                            "url": "https://news.google.com/rss/articles/x",
                            "descricao": ""}],
            "fontes": {"bing-html": {"ok": False, "n_resultados": 0},
                       "ddg-lite": {"ok": False, "n_resultados": 0},
                       "google-news-rss": {"ok": True, "n_resultados": 6}},
            "erros": {"bing-html": "HTTP 403",
                      "ddg-lite": "rede: sem resposta"}}
        r = p.pesquisar_com_fonte(
            "taxa selic hoje", buscar=lambda c, l: achado,
            abrir=lambda u: {"ok": False, "erro": "corpo curto 0"})
        self.assertFalse(r["ok"])  # gate intacto: continua reprovando
        self.assertEqual(r["motores"]["bing-html"],
                         {"n_resultados": 0, "erro": "HTTP 403"})
        self.assertEqual(r["motores"]["google-news-rss"]["n_resultados"], 6)
        texto = p.formatar(r)
        self.assertIn("bing-html=n0 HTTP 403", texto)
        self.assertIn("ddg-lite=n0 rede: sem resposta", texto)
        self.assertIn("google-news-rss=n6", texto)
        self.assertEqual(texto.count("google-news-rss=n6"), 1)

    def test_erro_de_motor_sem_url_gigante(self):
        achado = {
            "resultados": [{"titulo": "Selic", "fonte": "google-news-rss",
                            "url": "https://news.google.com/rss/articles/x",
                            "descricao": ""}],
            "fontes": {"bing-html": {"ok": False, "n_resultados": 0}},
            "erros": {"bing-html": "HTTP 403 https://exemplo.com/"
                      + "a" * 500}}
        r = p.pesquisar_com_fonte(
            "taxa selic hoje", buscar=lambda c, l: achado,
            abrir=lambda u: {"ok": False, "erro": "corpo curto 0"})
        self.assertLessEqual(len(r["motores"]["bing-html"]["erro"]), 60)
        self.assertNotIn("a" * 80, p.formatar(r))

    def test_bing_html_classe_com_extras_e_atributos(self):
        html = ('<li data-bm="1" class="b_algo b_algoBorder"><h2>'
                '<a href="https://exemplo.org/selic-hoje">Selic hoje'
                '</a></h2><div class="b_caption"><p>A taxa Selic hoje '
                'e 13,75%.</p></div></li>')
        itens, erro = p._buscar_bing_html(
            "taxa selic hoje", 3, http_get=lambda url: (200, html))
        self.assertEqual(erro, "")
        self.assertEqual(itens[0]["url"], "https://exemplo.org/selic-hoje")

    def test_bing_html_captcha_consentimento_e_rede_nomeados(self):
        casos = [((200, "<html>Please verify you are human captcha</html>"),
                  "captcha/anti-bot (sem itens)"),
                 ((200, "<html>We value your privacy - accept cookies"
                        "</html>"),
                  "consentimento (sem itens)"),
                 ((None, ""), "rede: sem resposta")]
        for resposta, esperado in casos:
            itens, erro = p._buscar_bing_html(
                "taxa selic hoje", 3, http_get=lambda url, r=resposta: r)
            self.assertEqual((itens, erro), ([], esperado))

    def test_rede_sem_resposta_nao_vira_sem_itens_nos_motores(self):
        for fn in (p._buscar_ddg_lite, p._buscar_bing_rss,
                   p._buscar_wikipedia, p._buscar_google_news_rss):
            itens, erro = fn("taxa selic hoje", 3,
                             http_get=lambda url: (None, ""))
            self.assertEqual((itens, erro), ([], "rede: sem resposta"))


class TestBraveYahooItem9(unittest.TestCase):
    def test_brave_parseia_snippet_com_valor(self):
        html = ('<div class="snippet svelte-x" data-type="web">'
                '<h2><a href="https://www.bcb.gov.br/selic">'
                'Taxa Selic hoje</a></h2>'
                '<div class="snippet-description">A taxa Selic hoje '
                'e 13,75% ao ano.</div></div>')
        itens, erro = p._buscar_brave(
            "taxa selic hoje", 3, http_get=lambda url: (200, html))
        self.assertEqual(erro, "")
        self.assertEqual(itens[0]["fonte"], "brave")
        self.assertIn("13,75%", itens[0]["descricao"])

    def test_yahoo_desembrulha_ru(self):
        html = ('<li class="dd_algo"><div class="compTitle">'
                '<h3><a href="https://r.search.yahoo.com/_ylt=x/'
                'RU=https%3A%2F%2Fexemplo.com.br%2Fselic/RK=2">'
                'Selic hoje 13,75%</a></h3></div>'
                '<div class="compText">Taxa Selic hoje em 13,75%.</div></li>')
        itens, erro = p._buscar_yahoo(
            "taxa selic hoje", 3, http_get=lambda url: (200, html))
        self.assertEqual(erro, "")
        self.assertEqual(itens[0]["url"], "https://exemplo.com.br/selic")
        self.assertEqual(itens[0]["fonte"], "yahoo")

    def test_brave_captcha_nomeado(self):
        itens, erro = p._buscar_brave(
            "selic", 3,
            http_get=lambda url: (200, "verify you are human captcha"))
        self.assertEqual(itens, [])
        self.assertIn("captcha", erro)


class TestAtualidadeMeteorologica(unittest.TestCase):
    def test_data_exata_tem_janela_curta_para_meteorologia(self):
        from datetime import timedelta
        hoje = p.datetime.now(p.timezone.utc).date()
        dois_dias = hoje - timedelta(days=2)
        self.assertTrue(p._data_no_maximo_dias(hoje.isoformat(), hoje, 1))
        self.assertFalse(p._data_no_maximo_dias(
            dois_dias.isoformat(), hoje, 1))

    def test_aplica_janela_curta_so_a_consultas_meteorologicas(self):
        self.assertTrue(p._consulta_meteorologica(
            "Qual é a temperatura atual em São Paulo?"))
        self.assertFalse(p._consulta_meteorologica(
            "Quem é o presidente atual do Brasil?"))

    def test_pagina_meteorologica_de_dois_dias_e_rejeitada(self):
        from datetime import timedelta
        hoje = p.datetime.now(p.timezone.utc).date()
        publicada = (hoje - timedelta(days=2)).isoformat()
        titulo = "Boletim meteorologico da cidade"
        url = "https://agenciabrasil.ebc.com.br/geral/noticia/temperatura-sp"
        pagina = {
            "ok": True, "titulo": titulo, "url_final": url,
            "origem_texto": "corpo_pagina",
            "texto": ("A temperatura atual em Sao Paulo é 18,5 °C e segue baixa, "
                      "segundo a Defesa Civil, que mantém a cidade em "
                      "estado de atenção. Publicado em " + publicada + "."),
        }
        r = p.pesquisar_com_fonte(
            "Qual é a temperatura atual em São Paulo?",
            buscar=_buscar([{"titulo": titulo, "url": url,
                             "descricao": "Boletim local sobre condicao meteorologica.",
                             "fonte": "teste"}]),
            abrir=lambda _url: pagina)
        self.assertFalse(r["ok"])
        self.assertTrue(any(
            "fonte meteorologica sem data" in x.get("motivo", "")
            for x in r["tentativas"]))

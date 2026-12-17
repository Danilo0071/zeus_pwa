import os, sys, unittest
from datetime import datetime
from unittest import mock
from zoneinfo import ZoneInfo
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from agentes import zeus_clima, zeus_codigo_arquivo as cod
from agentes import zeus_factual as zf

FALHA = {"ok": False, "erro": "x HTTP 432", "motores": "tavily=n0"}
FC = {"current": {"time": "2026-12-16T15:40", "temperature_2m": 31.2,
                  "relative_humidity_2m": 58, "apparent_temperature": 34.5,
                  "weather_code": 2, "wind_speed_10m": 9.4}}
AGORA = datetime(2026, 12, 16, 15, 40,
                 tzinfo=ZoneInfo("America/Sao_Paulo"))

class V12(unittest.TestCase):
    def assert_curto(self, r, max_linhas=4):
        self.assertLessEqual(len(r.splitlines()), max_linhas, r)
        for lixo in ("Fonte conferida", "hash", "sha256", "N::",
                     "OpenStreetMap", "Busca pública"):
            self.assertNotIn(lixo, r)

    def test_joalheria_preco_max_3_sem_pagina(self):
        lojas = [{"nome": "Joalheria %s" % x,
                  "endereco": "Rua %s, Centro" % x,
                  "telefone": "+55 31 90000-000%s" % x,
                  "fonte": "https://openstreetmap.org/node/%s" % x}
                 for x in "ABCDE"]
        r = zf.responder(
            "quero o preço de joalheria em Ipatinga",
            pesquisar=lambda c: FALHA, formatar=lambda res: "x",
            buscar_local=lambda termo, cidade: lojas)
        self.assertEqual(r.count("sem preço conferido"), 3)
        self.assertIn("Joalheria A: sem preço conferido", r)
        self.assertNotIn("Joalheria D", r)
        self.assertNotIn("Rua A", r); self.assertNotIn("http", r)
        self.assertTrue(r.endswith("Quer link ou endereço?"))
        self.assert_curto(r)

    def test_joalheria_preco_web_e_detalhe_so_se_pedir(self):
        res = {"ok": True, "titulo": "Joalheria Ouro Vale Ipatinga MG",
               "url": "https://exemplo.com/ouro-vale",
               "endereco": "Av. Central, 10, Centro",
               "trecho": "Loja em Ipatinga MG: colar de ouro por "
                         "R$ 1.299,00, endereço no centro."}
        r = zf.responder("preço de joalheria em Ipatinga",
                         pesquisar=lambda c: dict(res),
                         formatar=lambda x: "página inteira " * 50)
        self.assertEqual(
            r, "Joalheria Ouro Vale: R$ 1.299,00\n"
               "Quer link ou endereço?")
        r = zf.responder("preço de joalheria em Ipatinga, manda o link",
                         pesquisar=lambda c: dict(res),
                         formatar=lambda x: "página inteira")
        self.assertIn("Link: https://exemplo.com/ouro-vale", r)
        self.assertIn("Quer o endereço?", r)
        r = zf.responder("preço de joalheria em Ipatinga, qual o endereço?",
                         pesquisar=lambda c: dict(res),
                         formatar=lambda x: "página inteira")
        self.assertIn("Endereço: Av. Central, 10, Centro", r)
        self.assertNotIn("https://", r)
        self.assertIn("Quer o link?", r)

    def test_chaveiro_mais_perto_so_nome_e_numero(self):
        lojas = [
            {"nome": "Chaveiro Sem Numero", "endereco": "Rua A",
             "telefone": "", "fonte": "https://exemplo.com/a"},
            {"nome": "Chaveiro Central", "endereco": "Rua B",
             "telefone": "+55 31 91111-1111",
             "fonte": "https://exemplo.com/b"}]
        r = zf.responder(
            "quero o número do chaveiro mais perto, mais em conta",
            pesquisar=lambda c: FALHA, formatar=lambda res: "x",
            buscar_local=lambda termo, cidade: lojas)
        self.assertEqual(
            r, "Chaveiro Central: +55 31 91111-1111\n"
               "Quer link ou endereço?")
        r = zf.responder(
            "chaveiro mais perto",
            pesquisar=lambda c: FALHA, formatar=lambda res: "x",
            buscar_local=lambda termo, cidade: lojas[:1])
        self.assertIn("Chaveiro Sem Numero: sem número conferido", r)
        self.assertNotIn("Rua A", r); self.assertNotIn("http", r)
        self.assert_curto(r, 2)

    def test_noticia_dark_factual_resumo_curto(self):
        noticia = {"ok": True, "titulo": "Obra começa no centro",
                   "url": "https://exemplo.com/noticia",
                   "trecho": "A obra começou hoje e deve terminar "
                             "em março. " + "Detalhe longo. " * 30}
        r = zf.responder("notícias de Ipatinga hoje",
                         pesquisar=lambda c: dict(noticia),
                         formatar=lambda x: "página inteira " * 50)
        self.assertIn("A obra começou hoje", r)
        self.assertNotIn("https://", r)
        self.assertTrue(r.endswith("Quer o link?"))
        self.assert_curto(r, 2)
        dark = {"ok": True, "url": "https://exemplo.com/dark",
                "trecho": "Relatos recentes citam venda de dados "
                          "de empresas em fóruns fechados."}
        r = zf.responder("últimas novidades da dark web sobre IA",
                         pesquisar=lambda c: dict(dark),
                         formatar=lambda x: "Fonte: https://exemplo.com/dark "
                                            + dark["trecho"] + " hash abc")
        self.assertIn("venda de dados", r)
        self.assertNotIn("https://", r); self.assertNotIn("hash", r)
        self.assertTrue(r.endswith("Quer o link?"))
        # v19: Selic direta BCB, 1 linha com valor.
        with mock.patch.object(zf, "_cotacao_moeda_direta",
                               return_value="Selic hoje: 13,75% ao ano."):
            r = zf.responder("qual a taxa Selic hoje?",
                             pesquisar=lambda c: self.fail("fila"),
                             formatar=lambda x: "página inteira")
        self.assertEqual(r, "Selic hoje: 13,75% ao ano.")

    def test_clima_e_hora_so_o_pedido(self):
        zeus_clima._CACHE.clear()
        with mock.patch.object(zeus_clima, "_get_json", return_value=FC):
            r = zeus_clima.responder("sensação térmica em Ipatinga")
        self.assertEqual(r, "Ipatinga, MG: sensação de 34,5°C agora.")
        self.assertEqual(zf.responder("que horas são?", agora=AGORA),
                         "Agora são 15:40.")
        self.assertIn("16 de dezembro de 2026",
                      zf.responder("qual a data de hoje?", agora=AGORA))

    def test_guard_resumo_lista_sem_dump(self):
        longa = ("Aqui estão:\n"
                 "- Joalheria A: R$ 100,00 Fonte: https://a.exemplo\n"
                 "- Joalheria B: R$ 120,00 hash abc\n"
                 "- Joalheria C: R$ 130,00\n"
                 "- Joalheria D: R$ 140,00\n"
                 "Marketplace: https://facebook.com/marketplace")
        r = zf.aplicar_guard("preço de joalheria em Ipatinga", longa)
        self.assertEqual(r.count("Joalheria"), 3)
        self.assertNotIn("Joalheria D", r)
        self.assertNotIn("http", r); self.assertNotIn("hash", r)
        self.assertTrue(r.endswith("Quer link ou endereço?"))
        r = zf.aplicar_guard(
            "resume isso pra mim",
            "Primeira informação. Segunda informação. "
            "Terceira informação. Quarta informação longa demais.")
        self.assertNotIn("Quarta", r)
        self.assert_curto(r, 2)

    def test_codigo_arquivo_sem_despejar_codigo(self):
        r = cod.gerar("cria um script Python do clima de Ipatinga")
        self.assertTrue(r["ok"])
        self.assertNotIn("```", r["texto"])
        self.assertNotIn("urllib", r["texto"])
        self.assertIn("arquivo", r["texto"])
        self.assertIn("Quer que eu mostre o código aqui?", r["texto"])
        r = cod.gerar("cria um script Python do clima e mostra o código aqui")
        self.assertIn("```python", r["texto"])

if __name__ == "__main__":
    unittest.main()

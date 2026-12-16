import os, re, sys, unittest
from unittest import mock
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from agentes import zeus_clima, zeus_factual as zf

# v10 (ordem Danilo): e Ipatinga, nao a grafia errada. A entrada
# errada e entendida, mas consulta/titulo/fonte/erro/resposta
# NUNCA mostram a grafia errada — sempre Ipatinga MG.
ERRADA = re.compile(r"\bpatinga\b", re.I)
FALHA = {"ok": False, "erro": "x HTTP 432", "motores": "tavily=n0"}
FC = {"current": {"time": "2026-12-16T15:19", "temperature_2m": 31.2,
                  "relative_humidity_2m": 58, "apparent_temperature": 34.5,
                  "weather_code": 2, "wind_speed_10m": 9.4}}


class V10(unittest.TestCase):
    def assert_limpo(self, texto):
        self.assertIsNotNone(texto)
        self.assertIsNone(ERRADA.search(texto), texto)
        self.assertIn("Ipatinga", texto)

    def test_guincho_chaveiro_entrada_errada_variantes_e_resposta(self):
        for frase, termo in (("guincho em Patinga", "guincho"),
                             ("chaveiro em Patinga", "chaveiro"),
                             ("preciso de um guincho em Patinga MG", "guincho")):
            self.assertTrue(zf.eh_busca_local(frase), frase)
            self.assertEqual(zf.termo_local(frase), termo, frase)
            v = zf.variantes_busca_local(frase)
            for consulta in v:
                self.assert_limpo(consulta)
                self.assertIn("Ipatinga MG", consulta, consulta)
            lojas = [{"nome": "Guincho Central de Patinga",
                      "endereco": "Rua A, 1, Centro, Patinga",
                      "telefone": "+55 31 93333-3333",
                      "fonte": "https://exemplo.com/guincho-patinga"}]
            r = zf.responder(frase, pesquisar=lambda c: FALHA,
                             formatar=lambda res: "HTTP 432",
                             buscar_local=lambda t, c: lojas)
            self.assertIsNone(ERRADA.search(r), r)
            self.assertIn("93333-3333", r)
            self.assertNotIn("http", r)
            self.assertNotIn("HTTP 432", r)

    def test_titulo_e_fonte_da_busca_limpos(self):
        visto = []
        def pesquisar(consulta):
            visto.append(consulta)
            return {"ok": True}
        r = zf.responder(
            "chaveiro em Patinga", pesquisar=pesquisar,
            formatar=lambda res: ("Chaveiros em Patinga e Ipatinga\n"
                                  "Fonte: https://exemplo.com/patinga"))
        self.assertTrue(visto)
        for consulta in visto:
            self.assert_limpo(consulta)
        self.assert_limpo(r)
        self.assertIn("Ipatinga MG", r)
        self.assertNotIn("Ipatinga MG MG", r)

    def test_noticia_local_e_erro_limpo(self):
        v = zf.variantes_busca_local("notícias de Patinga hoje")
        for consulta in v:
            self.assert_limpo(consulta)
            self.assertIn("Ipatinga MG", consulta)
        r = zf.responder(
            "notícias de Patinga hoje", pesquisar=lambda c: {"ok": True},
            formatar=lambda res: "Manchete de Patinga\nFonte: jornal de Ipatinga")
        self.assert_limpo(r); self.assertIn("Ipatinga MG", r)
        # v19: dolar direto com valor, sem fila generica.
        with mock.patch.object(zf, "_cotacao_moeda_direta",
                               return_value="Dólar hoje: R$ 5,77."):
            r = zf.responder("cotação do dólar em Patinga hoje",
                             pesquisar=lambda c: FALHA,
                             formatar=lambda res: "erro")
        self.assertIsNone(ERRADA.search(r), r)
        self.assertIn("R$ 5,77", r)

    def test_clima_entrada_errada_sempre_ipatinga_mg(self):
        zeus_clima._CACHE.clear()
        with mock.patch.object(zeus_clima, "_get_json",
                               return_value=FC) as g:
            r = zeus_clima.responder("sensação térmica em Patinga agora?")
        self.assert_limpo(r)
        self.assertIn("Ipatinga, MG", r)
        self.assertEqual(g.call_count, 1)  # padrao, sem geocoding
        zeus_clima._CACHE.clear()
        with mock.patch.object(zeus_clima, "_get_json",
                               side_effect=OSError("rede")):
            r = zeus_clima.responder("clima em Patinga MG hoje")
        self.assert_limpo(r)
        self.assertIn("Ipatinga, MG", r)

    def test_guard_llm_e_normalizacao(self):
        r = zf.aplicar_guard("onde fica?", "Fica em Patinga, perto de Ipatinga.")
        self.assert_limpo(r)
        self.assertIn("Ipatinga MG", r)
        self.assertEqual(zf.normalizar_cidade("Patinga MG"), "Ipatinga MG")
        self.assertEqual(zf.normalizar_cidade("Patinga"), "Ipatinga MG")
        self.assertEqual(zf.limpar_saida_cidade("Ipatinga, MG"), "Ipatinga, MG")
        self.assertEqual(zf.limpar_saida_cidade("guincho+Ipatinga+MG"),
                         "guincho+Ipatinga+MG")
        # Caratinga e outra cidade: intacta.
        self.assertEqual(zf.normalizar_cidade("Caratinga MG"), "Caratinga MG")
        self.assertIsNone(ERRADA.search(zf.normalizar_cidade("Caratinga")))


if __name__ == "__main__":
    unittest.main()

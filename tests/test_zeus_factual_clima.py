import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from agentes import zeus_clima, zeus_factual  # noqa: E402

FC = {"current": {"time": "2026-12-16T14:30", "temperature_2m": 31.2,
                  "relative_humidity_2m": 58, "apparent_temperature": 34.5,
                  "weather_code": 2, "wind_speed_10m": 9.4}}


class TestClima(unittest.TestCase):
    def test_sensacao_ipatinga_padrao_sem_geocoding(self):
        with mock.patch.object(zeus_clima, "_get_json",
                               return_value=FC) as g:
            r = zeus_clima.responder(
                "qual a sensação térmica em Ipatinga agora?")
        self.assertIn("34,5", r)
        self.assertIn("Ipatinga, MG", r)
        self.assertNotIn("Open-Meteo", r)  # v12: fonte so se pedir
        self.assertNotIn("14:30", r)
        self.assertEqual(len(r.splitlines()), 1)
        # 1 chamada so (forecast): padrao nao geocodifica
        self.assertEqual(g.call_count, 1)
        params = g.call_args[0][1]
        self.assertEqual(params["latitude"], -19.4683)
        self.assertEqual(params["longitude"], -42.5367)
        self.assertIn("apparent_temperature", params["current"])

    def test_outra_cidade_geocodifica(self):
        geo = {"results": [{"name": "Belo Horizonte",
                            "admin1": "Minas Gerais",
                            "latitude": -19.92, "longitude": -43.94}]}
        with mock.patch.object(zeus_clima, "_get_json",
                               side_effect=[geo, FC]):
            r = zeus_clima.responder("como está o clima em Belo Horizonte?")
        self.assertIn("Belo Horizonte", r)

    def test_falha_honesta_sem_inventar(self):
        with mock.patch.object(zeus_clima, "_get_json",
                               side_effect=OSError("rede")):
            r = zeus_clima.responder("vai chover hoje?")
        self.assertIn("Não conferi", r)
        self.assertNotIn("°C", r)

    def test_nao_clima_none(self):
        self.assertIsNone(zeus_clima.responder("me conta uma piada"))
        self.assertIsNone(zeus_clima.responder("quanto tempo demora?"))


class TestFactual(unittest.TestCase):
    def test_frases_reais_roteiam(self):
        for frase in (
                "qual a sensação térmica em Ipatinga?",
                "qual a taxa Selic hoje?",
                "qual o preço do bitcoin agora?",
                "quanto está o dólar hoje?",
                "quem ganhou o jogo ontem, qual foi o placar?",
                "me fala as últimas notícias de hoje"):
            self.assertTrue(zeus_factual.eh_factual_atual(frase), frase)

    def test_conversa_normal_sem_busca(self):
        for frase in (
                "oi Zeus, tudo bem?",
                "o que você acha de morar em Ipatinga?",
                "escreve um código em Python pra somar dois números",
                "me conta uma piada",
                "explica o que é fotossíntese"):
            self.assertFalse(zeus_factual.eh_factual_atual(frase), frase)
            self.assertIsNone(zeus_factual.responder(frase), frase)

    def test_selic_vai_pra_busca_com_fonte(self):
        visto = {}

        def pesquisar(consulta):
            visto["consulta"] = consulta
            return {"ok": True, "url": "https://exemplo.com/selic",
                    "trecho": "Selic em 13,75% ao ano", "sha256": "abc"}

        r = zeus_factual.responder(
            "qual a taxa Selic hoje?", pesquisar=pesquisar,
            formatar=lambda res: "Fonte: %s %s hash %s" % (
                res["url"], res["trecho"], res["sha256"]))
        self.assertIn("Selic", visto["consulta"])
        self.assertIn("13,75%", r)
        self.assertNotIn("hash", r)
        self.assertIn("Quer o link?", r)

    def test_bitcoin_falha_erro_limpo_v6(self):
        r = zeus_factual.responder(
            "qual o preço do bitcoin agora?",
            pesquisar=lambda c: {"ok": False, "consulta": c,
                                 "erro": "nenhum resultado: brave=HTTP 429",
                                 "motores": {}, "tentativas": []},
            formatar=lambda res: "Erro exato: %s | motores: brave erro"
            % res["erro"])
        self.assertIn("Não conferi", r)
        self.assertNotIn("429", r)  # v6: diagnostico so log
        self.assertNotIn("motores", r)
        self.assertEqual(len(r.splitlines()), 1)
        self.assertNotIn("sem acesso", r.lower())
        self.assertNotIn("bloqueador", r.lower())

    def test_clima_nao_cai_na_busca_generica(self):
        with mock.patch.object(zeus_clima, "_get_json", return_value=FC):
            r = zeus_factual.responder(
                "qual a sensação térmica em Ipatinga agora?",
                pesquisar=lambda c: self.fail("nao devia buscar"),
                formatar=lambda res: "x")
        self.assertIn("34,5", r)


if __name__ == "__main__":
    unittest.main()

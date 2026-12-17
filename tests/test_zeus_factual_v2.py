import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from agentes import zeus_clima, zeus_factual  # noqa: E402

FC = {"current": {"time": "2026-12-16T14:30", "temperature_2m": 31.2,
                  "relative_humidity_2m": 58, "apparent_temperature": 34.5,
                  "weather_code": 2, "wind_speed_10m": 9.4}}
RECUSA = ("Mortal, não disponho de informações sobre as últimas "
          "novidades da Dark Web. Não tenho acesso direto a esses "
          "cantos obscuros. BTC/USDT R$ 42.979,80.")


def _pesq_ok(consulta):
    return {"ok": True, "url": "https://exemplo.com/noticia",
            "trecho": "trecho conferido", "sha256": "abc123",
            "consulta": consulta}


def _fmt(res):
    return "Fonte: %s %s hash %s" % (res["url"], res["trecho"],
                                     res["sha256"])


class TestV2(unittest.TestCase):
    def test_dark_web_novidades_roteia_busca(self):
        frase = ("me traz as últimas novidades da dark web sobre "
                 "IA e criptomoedas")
        self.assertTrue(zeus_factual.eh_factual_atual(frase))
        visto = {}
        r = zeus_factual.responder(
            frase,
            pesquisar=lambda c: visto.update(c=c) or _pesq_ok(c),
            formatar=_fmt)
        self.assertIn("dark web", visto["c"].lower())
        self.assertIn("noticias recentes", visto["c"])
        self.assertIn("trecho conferido", r)
        self.assertNotIn("hash", r)
        self.assertIn("Quer o link?", r)
        self.assertNotIn("42.979", r)

    def test_guard_bloqueador_substitui_por_busca(self):
        r = zeus_factual.aplicar_guard(
            "últimas novidades da dark web IA cripto", RECUSA,
            pesquisar=_pesq_ok, formatar=_fmt)
        self.assertIn("trecho conferido", r)
        self.assertNotIn("Fonte:", r)
        self.assertNotIn("não disponho", r.lower())
        self.assertNotIn("42.979", r)

    def test_guard_preco_btc_sem_fonte_busca(self):
        # v19: bitcoin direto com valor, preco inventado nao sai.
        with mock.patch.object(zeus_factual, "_cotacao_moeda_direta",
                               return_value="Bitcoin hoje: R$ 253.305."):
            r = zeus_factual.aplicar_guard(
                "qual o preço do bitcoin agora?",
                "O BTC está R$ 42.979,80 na Binance.",
                pesquisar=_pesq_ok, formatar=_fmt)
        self.assertIn("R$ 253.305", r)
        self.assertNotIn("Fonte:", r)
        self.assertNotIn("42.979", r)

    def test_guard_resposta_ok_intacta(self):
        ok = "Fonte: https://x.com BTC a US$ 90.000 hash abc"
        r = zeus_factual.aplicar_guard("preço do bitcoin agora?", ok,
                                       pesquisar=_pesq_ok,
                                       formatar=_fmt)
        self.assertIn("US$ 90.000", r)
        self.assertNotIn("https://", r); self.assertNotIn("hash", r)
        self.assertIn("Quer o link?", r)
        conversa = "Tudo bem por aqui, mortal."
        self.assertEqual(
            zeus_factual.aplicar_guard("oi Zeus, tudo bem?", conversa),
            conversa)

    def test_sensacao_ipatinga_e_conversa(self):
        with mock.patch.object(zeus_clima, "_get_json", return_value=FC):
            r = zeus_factual.responder(
                "qual a sensação térmica em Ipatinga agora?")
        self.assertIn("34,5", r)
        self.assertIsNone(zeus_factual.responder("oi Zeus, tudo bem?"))
        self.assertFalse(
            zeus_factual.eh_factual_atual("me conta uma piada"))


if __name__ == "__main__":
    unittest.main()

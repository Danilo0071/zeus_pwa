# -*- coding: utf-8 -*-
"""Prova de ligacao: bot, servidor e app usam o entendimento v85.

Le o codigo-fonte (sem subir bot, servidor ou rede) e confirma que o
comando fixo virou atalho, que o texto generico saiu do caminho e que
o selo de versao aparece no app.
"""
import unittest
from pathlib import Path

R = Path(__file__).resolve().parents[1]


def _ler(rel):
    return (R / rel).read_text(encoding="utf-8", errors="ignore")


class TestBotTelegram(unittest.TestCase):
    def test_bot_usa_o_entendimento_compartilhado(self):
        src = _ler("bot_telegram.py")
        self.assertIn("import zeus_entendimento as _ze", src)
        self.assertIn("_ze.instalar(globals())", src)
        self.assertIn("def _zeus_responder", src)
        self.assertIn("resp = _zeus_responder(texto, chat_id)", src)
        mod = _ler("agentes/zeus_entendimento.py")
        self.assertIn("def responder(texto, chat_id=None)", mod)
        self.assertIn("responder_em_camadas", mod)
        self.assertIn("licao_salvar", mod)

    def test_comando_fixo_deixou_de_ser_porta(self):
        src = _ler("bot_telegram.py")
        self.assertNotIn('if texto_lower == "status trade":', src)
        self.assertNotIn('elif texto_lower == "pausar trade":', src)
        self.assertIn("ATALHOS", _ler("agentes/zeus_entendimento.py"))

    def test_texto_generico_nao_aparece_mais(self):
        src = _ler("bot_telegram.py")
        self.assertNotIn("Poxa, meus servidores estão ocupados", src)
        self.assertIn("Nao consegui responder agora, Danilo", src)

    def test_trava_de_confirmacao_continua_antes_do_chat(self):
        src = _ler("bot_telegram.py")
        trecho = src[src.index("def tratar_update"):]
        i_conf = trecho.index("_tg_agentes_confirmacao")
        i_chat = trecho.index("_zeus_responder(texto, chat_id)")
        self.assertLess(i_conf, i_chat)


class TestServidorDoApp(unittest.TestCase):
    def test_servidor_usa_o_mesmo_entendimento(self):
        src = _ler("agentes/zeus_app_servidor.py")
        self.assertIn("classificar as _ze_classificar", src)
        self.assertIn("_ze_classificar(t, est)", src)
        self.assertIn('"versao_entendimento": _ZE_VERSAO', src)


class TestAppSemFallbackGenerico(unittest.TestCase):
    def test_previas_nao_respondem_mais_generico(self):
        for rel in ("zeus-previa.html", "ios/Zeus/Sources/preview.html",
                    "ios/Zeus/Resources/preview/index.html"):
            with self.subTest(arquivo=rel):
                html = _ler(rel)
                self.assertNotIn("Aham, tô acompanhando", html)
                self.assertIn("Pra eu não chutar", html)

    def test_selo_mostra_o_entendimento(self):
        js = _ler("zeus-app-fix.js")
        self.assertIn("ZEUS_ENT_VERSAO", js)
        self.assertIn("v85-entendimento", js)


if __name__ == "__main__":
    unittest.main(verbosity=2)

# -*- coding: utf-8 -*-
"""Testes da fatia 2 do item 31: comando de conectores no Telegram."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from agentes import zeus_conectores as zc  # noqa: E402


class TestDetectarPedidoPlugin(unittest.TestCase):
    def test_gatilhos_exatos(self):
        for texto in ("plugin", "plugins", "conector", "conectores",
                      "zeus plugin", "zeus plugins", "zeus conector",
                      "zeus conectores", "Plugins", "CONECTORES",
                      "zeus conectores!"):
            self.assertTrue(zc.detectar_pedido_plugin(texto), texto)

    def test_frases_comuns_nao_sao_comando(self):
        for texto in ("o plugin do telegram é bom",
                      "quero conectar o spotify",
                      "meus conectores estão funcionando?",
                      "plugin novo do chrome",
                      "", "   ", "zeus conectores agora"):
            self.assertFalse(zc.detectar_pedido_plugin(texto), texto)


class TestFormatarLista(unittest.TestCase):
    def test_conectada_e_nao_conectado(self):
        itens = [
            {"id": "google", "nome": "Google (Gmail, Calendar, Chat)",
             "conectado": False},
            {"id": "spotify", "nome": "Spotify", "conectado": True},
            {"id": "telegram", "nome": "Telegram", "conectado": True},
            {"id": "r2", "nome": "R2 (Cloudflare)", "conectado": False},
        ]
        txt = zc.formatar_lista_conectores(itens)
        self.assertTrue(txt.startswith("🔌 Conectores disponíveis:\n"))
        self.assertIn("1. Google (Gmail, Calendar, Chat) — não conectado", txt)
        self.assertIn("2. Spotify — conectada", txt)
        self.assertIn("3. Telegram — conectada", txt)
        self.assertIn("4. R2 (Cloudflare) — não conectado", txt)
        self.assertIn("Responda com o nome ou o número para conectar.", txt)

    def test_nao_exibe_valor_extra_do_item(self):
        itens = [{"id": "google", "nome": "Google", "conectado": False,
                  "valor": "SEGREDO_NAO_PODE_APARECER"}]
        txt = zc.formatar_lista_conectores(itens)
        self.assertNotIn("SEGREDO_NAO_PODE_APARECER", txt)


class TestInterpretarEscolha(unittest.TestCase):
    ITENS = [
        {"id": "google", "nome": "Google (Gmail, Calendar, Chat)",
         "conectado": False},
        {"id": "spotify", "nome": "Spotify", "conectado": True},
        {"id": "memoria_b2", "nome": "Memória B2 (Backblaze)",
         "conectado": False},
    ]

    def test_por_numero(self):
        r = zc.interpretar_escolha("1", self.ITENS)
        self.assertEqual(r["id"], "google")
        self.assertIs(r["conectado"], False)
        r = zc.interpretar_escolha("2", self.ITENS)
        self.assertEqual(r["id"], "spotify")
        self.assertIs(r["conectado"], True)

    def test_por_nome_com_acento_e_sem_acento(self):
        self.assertEqual(zc.interpretar_escolha("Spotify", self.ITENS)["id"],
                         "spotify")
        self.assertEqual(
            zc.interpretar_escolha("memoria b2", self.ITENS)["id"],
            "memoria_b2")
        self.assertEqual(
            zc.interpretar_escolha("Google", self.ITENS)["id"], "google")
        self.assertEqual(
            zc.interpretar_escolha("google (gmail, calendar, chat)",
                                   self.ITENS)["id"], "google")

    def test_fora_da_lista_ou_frase_devolve_none(self):
        for texto in ("0", "9", "quero o 1", "azul", ""):
            self.assertIsNone(zc.interpretar_escolha(texto, self.ITENS),
                              texto)

    def test_retorno_nao_carrega_segredo(self):
        itens = [{"id": "google", "nome": "Google", "conectado": False,
                  "valor": "SEGREDO_X"}]
        r = zc.interpretar_escolha("1", itens)
        self.assertEqual(set(r), {"id", "nome", "conectado"})
        self.assertNotIn("SEGREDO_X", str(r))


class TestPassoConector(unittest.TestCase):
    def _itens(self):
        return {c["id"]: c for c in zc.listar_conectores(lambda n: False)}

    def test_conectado_nao_gera_passo_de_reconexao(self):
        item = dict(self._itens()["spotify"], conectado=True)
        txt = zc.montar_passo_conector(item, lambda n: True)
        self.assertIn("já está conectada", txt)
        self.assertNotIn("link de autorização", txt)
        self.assertNotIn("Chaves necessárias", txt)
        self.assertNotIn("Página do provedor", txt)

    def test_escolha_conectada_pela_lista_nao_reconecta(self):
        itens = zc.listar_conectores(
            lambda n: n in ("TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID"))
        escolha = zc.interpretar_escolha("Telegram", itens)
        self.assertTrue(escolha["conectado"])
        item = [i for i in itens if i["id"] == "telegram"][0]
        txt = zc.montar_passo_conector(item, lambda n: True)
        self.assertIn("já está conectada", txt)
        self.assertNotIn("Chaves necessárias", txt)
        self.assertNotIn("Página do provedor", txt)

    def test_google_sem_chaves_avisa_nomes(self):
        item = self._itens()["google"]
        txt = zc.montar_passo_conector(item, lambda n: False)
        self.assertIn("GOOGLE_OAUTH_CLIENT_ID", txt)
        self.assertIn("GOOGLE_OAUTH_CLIENT_SECRET", txt)
        self.assertIn("não conectado", zc.formatar_lista_conectores(
            [{"id": "google", "nome": "Google", "conectado": False}]))

    def test_google_com_link_avisa_10_minutos(self):
        item = self._itens()["google"]
        url = "https://accounts.google.com/o/oauth2/v2/auth?state=abc"
        txt = zc.montar_passo_conector(
            item, lambda n: True,
            url_google="https://accounts.google.com/o/oauth2/v2/auth?state=abc")
        self.assertIn(url, txt)
        self.assertIn("10 minutos", txt)

    def test_google_erro_honesto(self):
        item = self._itens()["google"]
        txt = zc.montar_passo_conector(
            item, lambda n: True, erro_google="falhou agora")
        self.assertIn("Não consegui gerar o link", txt)
        self.assertIn("falhou agora", txt)

    def test_outros_mostram_so_nomes_e_link_sem_segredo(self):
        item = self._itens()["spotify"]
        registro = []

        def tem_chave(nome):
            registro.append(nome)
            return False

        txt = zc.montar_passo_conector(item, tem_chave)
        for nome in ("SPOTIFY_CLIENT_ID", "SPOTIFY_CLIENT_SECRET",
                     "SPOTIFY_REFRESH_TOKEN"):
            self.assertIn(nome, txt)
        self.assertIn("https://developer.spotify.com/dashboard", txt)
        self.assertIn("não envie senha nem token", txt)
        # Só nomes de chaves: nenhum valor entra na saída.
        self.assertTrue(all(isinstance(n, str) for n in registro))
        proibidos = ("AIza", "ghp_", "sk-", "xoxb-")
        for padrao in proibidos:
            self.assertNotIn(padrao, txt)

    def test_lista_geral_nao_contem_valor_de_chave(self):
        itens = zc.listar_conectores(lambda n: True,
                                     tem_token=lambda c: True)
        txt = zc.formatar_lista_conectores(itens)
        for item in itens:
            for nome in item.get("chaves_nomes") or []:
                valor_esperado = "VALOR_" + nome
                self.assertNotIn(valor_esperado, txt)
        self.assertNotIn("GOOGLE_OAUTH_CLIENT_SECRET=", txt)


if __name__ == "__main__":
    unittest.main()

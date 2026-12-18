# -*- coding: utf-8 -*-
"""Testes da fatia 5 do item 31: 4 conectores faltantes no catalogo
(slack, tiktok, linkedin, ze_delivery) e nomes no painel do PWA.
So nomes de chaves e textos; nenhum valor de segredo."""
import os
import sys
import unittest

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RAIZ)

from agentes import zeus_conectores as zc  # noqa: E402


def _checker(presentes):
    presentes = set(presentes)
    return lambda nome: nome in presentes


class TestCatalogo12(unittest.TestCase):
    def test_catalogo_tem_12_conectores(self):
        ids = [c["id"] for c in zc.CONECTORES]
        self.assertEqual(len(ids), 12)
        self.assertEqual(len(set(ids)), 12)
        for esperado in ("google", "spotify", "telegram", "github",
                         "tavily", "clima", "memoria_b2", "r2",
                         "slack", "tiktok", "linkedin", "ze_delivery"):
            self.assertIn(esperado, ids)

    def test_listar_conectores_devolve_12(self):
        itens = zc.listar_conectores(_checker([]))
        self.assertEqual(len(itens), 12)
        self.assertEqual([i["id"] for i in itens][-4:],
                         ["slack", "tiktok", "linkedin", "ze_delivery"])

    def test_4_novos_sem_chave_nao_conectados(self):
        itens = {c["id"]: c for c in zc.listar_conectores(_checker([]))}
        for cid in ("slack", "tiktok", "linkedin", "ze_delivery"):
            self.assertFalse(itens[cid]["conectado"], cid)
            self.assertEqual(itens[cid]["acao"], "Conectar")

    def test_slack_exige_token_e_canal(self):
        so_token = {c["id"]: c for c in zc.listar_conectores(
            _checker(["SLACK_BOT_TOKEN"]))}
        self.assertFalse(so_token["slack"]["conectado"])
        completo = {c["id"]: c for c in zc.listar_conectores(
            _checker(["SLACK_BOT_TOKEN", "SLACK_CHANNEL_ID"]))}
        self.assertTrue(completo["slack"]["conectado"])

    def test_tiktok_exige_key_e_secret(self):
        parcial = {c["id"]: c for c in zc.listar_conectores(
            _checker(["TIKTOK_CLIENT_KEY"]))}
        self.assertFalse(parcial["tiktok"]["conectado"])
        completo = {c["id"]: c for c in zc.listar_conectores(
            _checker(["TIKTOK_CLIENT_KEY", "TIKTOK_CLIENT_SECRET"]))}
        self.assertTrue(completo["tiktok"]["conectado"])

    def test_linkedin_exige_id_e_secret(self):
        parcial = {c["id"]: c for c in zc.listar_conectores(
            _checker(["LINKEDIN_CLIENT_ID"]))}
        self.assertFalse(parcial["linkedin"]["conectado"])
        completo = {c["id"]: c for c in zc.listar_conectores(
            _checker(["LINKEDIN_CLIENT_ID", "LINKEDIN_CLIENT_SECRET"]))}
        self.assertTrue(completo["linkedin"]["conectado"])

    def test_ze_delivery_so_conecta_com_token(self):
        sem = {c["id"]: c for c in zc.listar_conectores(_checker([]))}
        self.assertFalse(sem["ze_delivery"]["conectado"])
        com = {c["id"]: c for c in zc.listar_conectores(
            _checker(["ZE_DELIVERY_TOKEN"]))}
        self.assertTrue(com["ze_delivery"]["conectado"])

    def test_nomes_das_chaves_so_corpo_e_link(self):
        itens = zc.listar_conectores(_checker([]))
        todos = {i["id"]: i for i in itens}
        self.assertEqual(todos["slack"]["chaves_nomes"],
                         ["SLACK_BOT_TOKEN", "SLACK_CHANNEL_ID",
                          "SLACK_APP_TOKEN"])
        self.assertEqual(todos["tiktok"]["chaves_nomes"],
                         ["TIKTOK_CLIENT_KEY", "TIKTOK_CLIENT_SECRET",
                          "TIKTOK_REDIRECT_URI"])
        self.assertEqual(todos["linkedin"]["chaves_nomes"],
                         ["LINKEDIN_CLIENT_ID", "LINKEDIN_CLIENT_SECRET",
                          "LINKEDIN_REDIRECT_URI"])
        self.assertEqual(todos["ze_delivery"]["chaves_nomes"],
                         ["ZE_DELIVERY_TOKEN"])
        for cid in ("slack", "tiktok", "linkedin", "ze_delivery"):
            self.assertTrue(todos[cid]["link"].startswith("https://"), cid)
            for campo in ("nome", "descricao", "instrucao"):
                self.assertTrue(todos[cid][campo].strip(), (cid, campo))

    def test_formatar_lista_mostra_12(self):
        txt = zc.formatar_lista_conectores(
            zc.listar_conectores(_checker([])))
        linhas = [l for l in txt.splitlines()
                  if l[:1].isdigit() and ". " in l]
        self.assertEqual(len(linhas), 12)
        self.assertIn("12. Ze Delivery — não conectado", txt)


class TestPainelPwa(unittest.TestCase):
    def test_painel_cita_os_nomes_novos(self):
        js = open(os.path.join(RAIZ, "zeus-interface.js"),
                  encoding="utf-8").read()
        trecho = js[js.index("zi-painel-conectores"):]
        trecho = trecho[:1200]
        for nome in ("Slack (#zeus)", "TikTok", "LinkedIn", "Zé Delivery"):
            self.assertIn(nome, trecho)
        self.assertIn("Status real", trecho)
        self.assertIn("sem mostrar segredo", trecho)


if __name__ == "__main__":
    unittest.main()

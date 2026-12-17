# -*- coding: utf-8 -*-
"""Testes do catálogo puro de conectores (item 31, fatia 1)."""
import os
import re
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from agentes import zeus_conectores as zc  # noqa: E402


def _checker(presentes, registro=None):
    presentes = set(presentes)

    def tem_chave(nome):
        if registro is not None:
            registro.append(nome)
        return nome in presentes

    return tem_chave


class TestCatalogoConectores(unittest.TestCase):
    def test_lista_todos_os_conectores_conhecidos(self):
        ids = [c["id"] for c in zc.CONECTORES]
        for esperado in ("google", "spotify", "telegram", "github",
                         "tavily", "clima", "memoria_b2", "r2"):
            self.assertIn(esperado, ids)

    def test_sem_chaves_nenhum_conectado_exceto_clima(self):
        itens = {c["id"]: c for c in zc.listar_conectores(_checker([]))}
        self.assertTrue(itens["clima"]["conectado"])
        self.assertEqual(itens["clima"]["acao"], "conectado")
        for cid in ("google", "spotify", "telegram", "github",
                    "tavily", "memoria_b2", "r2"):
            self.assertFalse(itens[cid]["conectado"], cid)
            self.assertEqual(itens[cid]["acao"], "Conectar")

    def test_google_so_com_chaves_fica_conectado(self):
        chaves = _checker(["GOOGLE_OAUTH_CLIENT_ID",
                           "GOOGLE_OAUTH_CLIENT_SECRET"])
        itens = {c["id"]: c for c in zc.listar_conectores(chaves)}
        self.assertTrue(itens["google"]["conectado"])
        self.assertEqual(itens["google"]["acao"], "conectado")

    def test_google_com_token_ausente_nao_conecta(self):
        chaves = _checker(["GOOGLE_OAUTH_CLIENT_ID",
                           "GOOGLE_OAUTH_CLIENT_SECRET"])
        sem_token = lambda nome: False
        itens = {c["id"]: c for c in zc.listar_conectores(
            chaves, tem_token=sem_token)}
        self.assertFalse(itens["google"]["conectado"])
        self.assertEqual(itens["google"]["acao"], "Conectar")

    def test_google_com_token_presente_conecta(self):
        chaves = _checker(["GOOGLE_OAUTH_CLIENT_ID",
                           "GOOGLE_OAUTH_CLIENT_SECRET"])
        itens = {c["id"]: c for c in zc.listar_conectores(
            chaves, tem_token=lambda nome: nome == zc.CHAVE_TOKEN_GOOGLE)}
        self.assertTrue(itens["google"]["conectado"])

    def test_spotify_exige_as_tres_chaves(self):
        parcial = _checker(["SPOTIFY_CLIENT_ID", "SPOTIFY_CLIENT_SECRET"])
        itens = {c["id"]: c for c in zc.listar_conectores(parcial)}
        self.assertFalse(itens["spotify"]["conectado"])
        self.assertEqual(itens["spotify"]["acao"], "Conectar")

        completo = _checker(["SPOTIFY_CLIENT_ID", "SPOTIFY_CLIENT_SECRET",
                             "SPOTIFY_REFRESH_TOKEN"])
        itens = {c["id"]: c for c in zc.listar_conectores(completo)}
        self.assertTrue(itens["spotify"]["conectado"])

    def test_telegram_exige_token_e_chat_id(self):
        itens = {c["id"]: c for c in zc.listar_conectores(
            _checker(["TELEGRAM_BOT_TOKEN"]))}
        self.assertFalse(itens["telegram"]["conectado"])
        itens = {c["id"]: c for c in zc.listar_conectores(
            _checker(["TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID"]))}
        self.assertTrue(itens["telegram"]["conectado"])

    def test_github_aceita_qualquer_uma_das_chaves(self):
        um = {c["id"]: c for c in zc.listar_conectores(
            _checker(["GITHUB_TOKEN"]))}
        self.assertTrue(um["github"]["conectado"])
        outro = {c["id"]: c for c in zc.listar_conectores(
            _checker(["GITHUB_API_KEY"]))}
        self.assertTrue(outro["github"]["conectado"])

    def test_tavily(self):
        sem = {c["id"]: c for c in zc.listar_conectores(_checker([]))}
        com = {c["id"]: c for c in zc.listar_conectores(
            _checker(["TAVILY_API_KEY"]))}
        self.assertFalse(sem["tavily"]["conectado"])
        self.assertTrue(com["tavily"]["conectado"])

    def test_memoria_b2_aceita_alternativas(self):
        chaves = _checker(["B2_KEY_ID", "B2_APPLICATION_KEY",
                           "B2_BUCKET_NAME"])
        itens = {c["id"]: c for c in zc.listar_conectores(chaves)}
        self.assertTrue(itens["memoria_b2"]["conectado"])
        sem = {c["id"]: c for c in zc.listar_conectores(
            _checker(["B2_KEY_ID", "B2_APP_KEY"]))}
        self.assertFalse(sem["memoria_b2"]["conectado"])

    def test_r2_exige_as_quatro_chaves(self):
        tres = _checker(["R2_ACCOUNT_ID", "R2_ACCESS_KEY_ID",
                         "R2_SECRET_ACCESS_KEY"])
        itens = {c["id"]: c for c in zc.listar_conectores(tres)}
        self.assertFalse(itens["r2"]["conectado"])
        quatro = _checker(["R2_ACCOUNT_ID", "R2_ACCESS_KEY_ID",
                           "R2_SECRET_ACCESS_KEY", "R2_BUCKET"])
        itens = {c["id"]: c for c in zc.listar_conectores(quatro)}
        self.assertTrue(itens["r2"]["conectado"])

    def test_tem_chave_recebe_so_nomes_e_devolve_so_booleano(self):
        registro = []
        itens = zc.listar_conectores(_checker([], registro))
        nomes_validos = {n for c in zc.CONECTORES for n in zc._nomes_chaves(c)}
        self.assertTrue(registro)
        self.assertTrue(set(registro) <= nomes_validos)
        for item in itens:
            self.assertIsInstance(item["conectado"], bool)
            for campo in ("id", "nome", "descricao", "acao",
                          "instrucao", "link", "detalhe_conectado"):
                self.assertIsInstance(item[campo], str)
            self.assertIsInstance(item["chaves_nomes"], list)
            for nome in item["chaves_nomes"]:
                self.assertIn(nome, nomes_validos)

    def test_excecao_no_checker_vira_falso(self):
        def quebra(nome):
            raise RuntimeError("falhou")

        itens = {c["id"]: c for c in zc.listar_conectores(quebra)}
        self.assertFalse(itens["google"]["conectado"])
        self.assertTrue(itens["clima"]["conectado"])

    def test_nenhum_valor_hardcoded_no_modulo(self):
        caminho = os.path.join(os.path.dirname(os.path.dirname(
            os.path.abspath(__file__))), "agentes", "zeus_conectores.py")
        with open(caminho, "r", encoding="utf-8") as f:
            texto = f.read()
        # Padrões típicos de chave/token real não podem aparecer no módulo.
        proibidos = [
            r"AIza[0-9A-Za-z_\-]{20,}",
            r"sk-[0-9A-Za-z]{20,}",
            r"ghp_[0-9A-Za-z]{20,}",
            r"xox[baprs]-[0-9A-Za-z\-]{10,}",
            r"\b[0-9]{8,}:AA[0-9A-Za-z_\-]{20,}",
        ]
        for padrao in proibidos:
            self.assertIsNone(re.search(padrao, texto), padrao)


if __name__ == "__main__":
    unittest.main()

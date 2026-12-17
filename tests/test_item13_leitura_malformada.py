"""Item13: leitura GitHub malformada não vira inexistente.

Só 404 confirmado retorna None/vazio; 200 sem content, base64
inválido ou UTF-8 inválido levanta GitHubErro (fail-closed).
"""
import base64
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "agentes"))

from zeus_github_cliente import ClienteGitHub, GitHubErro  # noqa: E402


def cliente(status, dados):
    return ClienteGitHub(token="x", transporte=lambda *a: (status, dados))


class TestLeituraMalformada(unittest.TestCase):
    def test_404_confirmado_vira_none(self):
        c = cliente(404, {"message": "Not Found"})
        self.assertIsNone(c.ler_arquivo_texto("a.py"))
        self.assertIsNone(c.sha_arquivo("a.py", "main"))

    def test_200_sem_content_bloqueia(self):
        for dados in ({}, {"content": None}, {"content": ""},
                      {"content": "  \n"}, {"content": 123}, []):
            with self.assertRaises(GitHubErro):
                cliente(200, dados).ler_arquivo_texto("a.py")

    def test_200_base64_invalido_bloqueia(self):
        with self.assertRaises(GitHubErro):
            cliente(200, {"content": "!!!nao-base64!!!"}).ler_arquivo_texto("a.py")

    def test_200_utf8_invalido_bloqueia(self):
        conteudo = base64.b64encode(b"\xff\xfe\x00").decode()
        with self.assertRaises(GitHubErro):
            cliente(200, {"content": conteudo}).ler_arquivo_texto("a.py")

    def test_500_com_404_na_mensagem_nao_vira_none(self):
        c = cliente(500, {"message": "erro interno 404 no backend"})
        with self.assertRaises(GitHubErro):
            c.ler_arquivo_texto("a.py")

    def test_200_valido_le_texto_e_sha(self):
        conteudo = base64.b64encode("olá\n".encode()).decode()
        c = cliente(200, {"content": conteudo, "sha": "abc123"})
        self.assertEqual(c.ler_arquivo_texto("a.py"), "olá\n")
        self.assertEqual(c.sha_arquivo("a.py", "main"), "abc123")
        with self.assertRaises(GitHubErro):
            cliente(200, {}).sha_arquivo("a.py", "main")


if __name__ == "__main__":
    unittest.main()

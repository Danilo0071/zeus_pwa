# -*- coding: utf-8 -*-
"""Cartão OAuth Spotify: clique -> login oficial -> volta -> token no cofre."""
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from agentes import zeus_conectores as zc
from agentes import zeus_spotify_auth as zsa

REDIRECT = "https://zeuspwa-fmt3t7spxp56vcqcpomu9k.streamlit.app/"


class Cofre:
    def __init__(self):
        self.dados = {}

    def get(self, chave):
        return self.dados.get(chave)

    def put(self, chave, corpo):
        self.dados[chave] = corpo
        return True


class Resp:
    status_code = 200

    def json(self):
        return {"access_token": "acc-teste", "refresh_token": "ref-teste",
                "scope": zsa.ESCOPOS}


class RespProva:
    status_code = 200

    def json(self):
        return {"id": "danilo-teste"}


def _cliente(cofre, post=None, get=None):
    segredos = {"SPOTIFY_CLIENT_ID": "cid", "SPOTIFY_CLIENT_SECRET": "csec"}
    return zsa.ClienteSpotifyAuth(
        segredos.get, cofre.get, cofre.put,
        http_post=post or (lambda *a, **k: Resp()),
        http_get=get or (lambda *a, **k: RespProva()))


def test_cartao_um_clique_url_oficial_e_state_guardado():
    cofre = Cofre()
    url, erro = _cliente(cofre).url_autorizacao_guardando_state(REDIRECT)
    assert erro is None
    assert url.startswith("https://accounts.spotify.com/authorize?")
    assert "state=spotify." in url
    assert "csec" not in url
    assert zsa.CHAVE_STATE_B2 in cofre.dados


def test_volta_salva_token_no_cofre_sem_devolver_token():
    cofre = Cofre()
    cli = _cliente(cofre)
    url, _ = cli.url_autorizacao_guardando_state(REDIRECT)
    state = json.loads(cofre.dados[zsa.CHAVE_STATE_B2])["state"]
    res = cli.concluir_autorizacao("codigo", state, REDIRECT)
    assert res == {"ok": True}
    salvo = json.loads(cofre.dados[zsa.CHAVE_TOKEN_B2])
    assert salvo["refresh_token"] == "ref-teste"
    assert cli.refresh_token_salvo() == "ref-teste"
    # state é uso único
    assert cli.concluir_autorizacao("codigo", state, REDIRECT)["ok"] is False


def test_state_errado_nao_salva_nada():
    cofre = Cofre()
    cli = _cliente(cofre)
    cli.url_autorizacao_guardando_state(REDIRECT)
    res = cli.concluir_autorizacao("codigo", "spotify.errado", REDIRECT)
    assert res["ok"] is False
    assert zsa.CHAVE_TOKEN_B2 not in cofre.dados


def test_catalogo_spotify_conectado_por_token_cofre_ou_legado():
    tem_app = lambda n: n in ("SPOTIFY_CLIENT_ID", "SPOTIFY_CLIENT_SECRET")
    itens = {i["id"]: i for i in zc.listar_conectores(
        tem_app, tem_token=lambda c: c == zc.CHAVE_TOKEN_SPOTIFY)}
    assert itens["spotify"]["conectado"] is True
    assert itens["spotify"]["cartao_oauth"] is True
    legado = lambda n: tem_app(n) or n == "SPOTIFY_REFRESH_TOKEN"
    itens2 = {i["id"]: i for i in zc.listar_conectores(
        legado, tem_token=lambda c: False)}
    assert itens2["spotify"]["conectado"] is True
    itens3 = {i["id"]: i for i in zc.listar_conectores(
        tem_app, tem_token=lambda c: False)}
    assert itens3["spotify"]["conectado"] is False


def test_escopo_menor_nao_salva_nem_conecta():
    class RespSemEscopo(Resp):
        def json(self):
            return {"access_token": "a", "refresh_token": "r",
                    "scope": "user-read-playback-state"}
    cofre = Cofre()
    cli = _cliente(cofre, post=lambda *a, **k: RespSemEscopo())
    cli.url_autorizacao_guardando_state(REDIRECT)
    state = json.loads(cofre.dados[zsa.CHAVE_STATE_B2])["state"]
    res = cli.concluir_autorizacao("codigo", state, REDIRECT)
    assert res["ok"] is False and "playlist-read-private" in res["erro"]
    assert zsa.CHAVE_TOKEN_B2 not in cofre.dados


def test_prova_identidade_falha_nao_salva():
    class Resp401:
        status_code = 401

        def json(self):
            return {}
    cofre = Cofre()
    cli = _cliente(cofre, get=lambda *a, **k: Resp401())
    cli.url_autorizacao_guardando_state(REDIRECT)
    state = json.loads(cofre.dados[zsa.CHAVE_STATE_B2])["state"]
    res = cli.concluir_autorizacao("codigo", state, REDIRECT)
    assert res["ok"] is False
    assert zsa.CHAVE_TOKEN_B2 not in cofre.dados


def test_token_vazio_no_cofre_nao_conta_conectado():
    cache = {}
    listar = lambda c: [(c, 2)]  # {} = marcador vazio
    assert zc.token_existe_cached(cache, "memoria/x.json", listar, 1000.0) is False
    cache2 = {}
    listar2 = lambda c: [(c, 200)]
    assert zc.token_existe_cached(cache2, "memoria/x.json", listar2, 1000.0) is True

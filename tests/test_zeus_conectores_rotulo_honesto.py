# -*- coding: utf-8 -*-
"""Item 31: rotulo honesto (Iris e1208301, 29/12/2026).

Reescrito sobre o codigo atual: CATALOGO 25, /conectores devolve so os
13 visiveis, OAuth so conectado com token provado, e conector sem
*_acao no chat e "nenhuma" (selo sem funcao nao promete acao).
Hermetico: _oauth_ler/oauth_token_valido/_slack_env_provado mockados,
sem ler ~/.zeus_oauth.json nem rede.
"""
import os
import pathlib
import sys
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "agentes"))
import zeus_app_servidor as srv
from zeus_app_servidor import CATALOGO, CONECTORES_VISIVEIS, OAUTH_PROVEDORES

APP = {"spotify", "github", "tavily", "clima", "relogio", "slack",
       "telegram", "binance_demo", "tiktok", "google", "discord"}
INTERNO = {"memoria_b2", "r2", "gemini", "groq"}
NENHUMA = {"whatsapp", "linkedin", "ze_delivery", "facebook", "notion",
           "gitlab", "strava", "x", "mercado_livre", "shopee"}


def _status(env):
    with mock.patch.object(srv, "_oauth_ler", return_value={}), \
            mock.patch.object(srv, "oauth_token_valido", return_value=""), \
            mock.patch.object(srv, "_slack_env_provado", return_value=False):
        return {i["id"]: i for i in srv.status_conectores(env)}


def test_catalogo_24_com_acao_classificada():
    ids = {c[0] for c in CATALOGO}
    assert len(CATALOGO) == 25 and len(ids) == 25
    mapa = {c[0]: c[3] for c in CATALOGO}
    assert {k for k, v in mapa.items() if v == "app"} == APP
    assert {k for k, v in mapa.items() if v == "interno"} == INTERNO
    assert {k for k, v in mapa.items() if v == "nenhuma"} == NENHUMA
    assert (len(APP), len(INTERNO), len(NENHUMA)) == (11, 4, 10)
    assert hasattr(srv, "discord_acao")


def test_status_devolve_so_visiveis_13():
    st = _status({})
    assert list(st) == list(CONECTORES_VISIVEIS)
    assert len(st) == 13
    assert not any(i["conectado"] for i in st.values())
    assert all(i["rotulo"] == "nao_configurado" for i in st.values())


def test_chave_solta_nao_finge_oauth_conectado():
    env = {"GOOGLE_ACCESS_TOKEN": "x", "DISCORD_ACCESS_TOKEN": "x",
           "FACEBOOK_ACCESS_TOKEN": "x", "NOTION_ACCESS_TOKEN": "x",
           "WHATSAPP_TOKEN": "x", "LINKEDIN_ACCESS_TOKEN": "x",
           "SLACK_BOT_TOKEN": "x"}
    st = _status(env)
    for cid in ("google", "discord", "facebook", "notion", "slack"):
        assert st[cid]["conectado"] is False, cid
    assert st["whatsapp"]["rotulo"] == "sem_acao"
    # LinkedIn e OAuth: chave solta nao conecta nem vira sem_acao.
    assert st["linkedin"]["conectado"] is False
    assert st["linkedin"]["rotulo"] == "nao_configurado"


def test_spotify_servidor_exige_refresh_env():
    base = {"SPOTIFY_CLIENT_ID": "x", "SPOTIFY_CLIENT_SECRET": "x"}
    assert _status(base)["spotify"]["conectado"] is False
    com = dict(base, SPOTIFY_REFRESH_TOKEN="x")
    assert _status(com)["spotify"]["rotulo"] == "conectado_app"


def test_oauth_provedores_redirect_e_escopo():
    assert set(OAUTH_PROVEDORES) == {
        "slack", "github", "google", "discord", "linkedin", "tiktok",
        "facebook", "notion", "gitlab", "strava", "x", "mercado_livre"}
    assert OAUTH_PROVEDORES["discord"]["scope"] == "identify guilds"
    assert OAUTH_PROVEDORES["discord"]["authorize"] == \
        "https://discord.com/oauth2/authorize"
    with mock.patch.dict(os.environ, {}, clear=True):
        falta = srv.oauth_inicio("discord", host="exemplo.test")
    assert falta["ok"] is False
    assert falta["redirect_uri"] == \
        "https://exemplo.test/oauth/discord/callback"
    assert "DISCORD_CLIENT_ID" in falta["passo"]


def test_oauth_inicio_discord_com_app_registrado_gera_url_oficial():
    env = {"DISCORD_CLIENT_ID": "cid-teste",
           "DISCORD_CLIENT_SECRET": "seg-teste"}
    with mock.patch.dict(os.environ, env, clear=True), \
            mock.patch.object(srv, "_oauth_ler", return_value={}), \
            mock.patch.object(srv, "_oauth_salvar", return_value=None):
        res = srv.oauth_inicio("discord", host="exemplo.test")
    assert res["ok"] is True
    assert res["url"].startswith("https://discord.com/oauth2/authorize?")
    assert "redirect_uri=https%3A%2F%2Fexemplo.test%2Foauth%2Fdiscord%2Fcallback" in res["url"]
    assert "scope=identify+guilds" in res["url"]
    assert "seg-teste" not in res["url"]

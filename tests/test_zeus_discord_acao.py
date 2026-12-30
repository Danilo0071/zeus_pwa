# -*- coding: utf-8 -*-
"""Discord: acao real sem clique do Danilo (transporte falso)."""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "agentes"))
import zeus_app_servidor as srv


def test_nao_e_comando_discord():
    assert srv.discord_acao("toca uma musica") is None
    assert srv.discord_acao("discord") is None


def test_sem_token_erro_especifico():
    res = srv.discord_acao("quais meus servidores no Discord?",
                           _token=lambda: "")
    assert res["acao"] == "discord_sem_token"
    assert "Conectores" in res["resposta"]


def test_lista_servidores_real():
    def get(caminho, token):
        assert caminho == "/users/@me/guilds" and token == "tok"
        return 200, [{"name": "Servidor A"}, {"name": "Servidor B"}]
    res = srv.discord_acao("lista meus servidores do Discord",
                           _get=get, _token=lambda: "tok")
    assert res["acao"] == "discord_servidores"
    assert res["dados"]["servidores"] == ["Servidor A", "Servidor B"]
    assert "2" in res["resposta"]


def test_erro_http_especifico():
    res = srv.discord_acao("quantos servidores tenho no Discord?",
                           _get=lambda c, t: (401, []),
                           _token=lambda: "tok")
    assert res["acao"] == "discord_erro" and "401" in res["resposta"]


def test_roteado_no_executar_comando():
    # Sem token provado neste ambiente de teste, a rota responde o
    # erro especifico do Discord em vez de cair no generico/LLM.
    from unittest import mock
    with mock.patch.object(srv, "oauth_token_valido", return_value=""):
        res = srv.executar_comando("quais meus servidores no Discord?")
    assert res["acao"] == "discord_sem_token"

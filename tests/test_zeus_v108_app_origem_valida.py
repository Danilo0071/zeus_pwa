# -*- coding: utf-8 -*-
"""Prova R55 (Toqi): pedido do app precisa entrar com origem valida na ponte."""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "agentes"))

from agentes import zeus_codespace as zc
from agentes.zeus_ponte_muse import ORIGENS


def test_app_envia_origem_da_allowlist(monkeypatch):
    visto = {}

    def fake(texto, origem="zeus_chat", plano=None):
        visto["origem"] = origem
        visto["plano"] = plano
        return "NAVEGADOR:" + str(texto)

    monkeypatch.setattr(zc, "pedir_tarefa_navegador", fake)
    r = zc.interceptar_app("entra no GitHub e busca zeus_pwa")
    assert r and r.startswith("NAVEGADOR:")
    assert visto["origem"] in ORIGENS
    assert visto["origem"] == "app"
    assert visto["plano"] and visto["plano"].get("site") == "github"


def test_sem_site_nao_chama_ponte(monkeypatch):
    def fake(*a, **k):
        raise AssertionError("nao devia chamar a ponte")

    monkeypatch.setattr(zc, "pedir_tarefa_navegador", fake)
    assert zc.interceptar_app("o que e github?") is None

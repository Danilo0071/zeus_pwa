# -*- coding: utf-8 -*-
"""Nemotron pendurado nao segura o Zeus; Groq entra visivel.
Pedido vulnerabilidade da rede dele nao cai na generica. Offline."""
import os
import sys
import time
from pathlib import Path

R = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(R / "agentes"))
sys.path.insert(0, str(R))

try:
    import streamlit  # noqa
except Exception:
    import types
    from unittest.mock import MagicMock
    sys.modules.setdefault("streamlit", MagicMock())

import zeus_app_servidor as srv
import zeus_interpretacao_llm as zi


def _env(monkeypatch):
    for k in ("VENICE_API_KEY", "ZEUS_RESERVA_SEM_FILTRO",
              "ZEUS_APP_SEM_FILTRO", "GEMINI_API_KEY"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("NVIDIA_API_KEY", "x")
    monkeypatch.setenv("GROQ_API_KEY", "y")
    monkeypatch.setenv("ZEUS_LLM_PRAZO_TOTAL_S", "4")


def test_nemotron_pendurado_cai_pra_groq_visivel(monkeypatch):
    _env(monkeypatch)
    calls = []

    def fake(provedor, mensagens, tokens, temperatura,
             json_mode=False, timeout=10, classe=None):
        calls.append(provedor)
        if provedor == "nvidia":
            time.sleep(5)  # pendurado tipo 29/12
            return "tarde demais", ""
        return "resposta groq", ""

    monkeypatch.setattr(srv, "_enviar_llm", fake)
    t0 = time.time()
    texto, erro = srv._llm_diag("oi", tokens=100, classe="tarefa")
    dt = time.time() - t0
    assert texto == "resposta groq"
    assert calls == ["nvidia", "groq"], calls
    assert "fallback visivel" in erro and "groq" in erro
    assert dt < 3.5, dt  # nunca minutos


def test_rede_autorizada_sem_llm(monkeypatch):
    _env(monkeypatch)
    monkeypatch.setattr(srv, "_enviar_llm",
                        lambda *a, **k: (_ for _ in ()).throw(
                            AssertionError("nao devia chamar LLM")))
    for frase in ("Zeus as vulnerabilidade da minha rede",
                  "verifica a seguranca do meu wifi",
                  "scan de portas abertas no roteador de casa"):
        r = srv.conversar(frase)
        assert r["fonte"] == "rede_autorizada", (frase, r)
        assert "nmap" in r["resposta"]
        assert "Nao consegui pensar" not in r["resposta"]
    d = srv.interpretar_sentido("Zeus as vulnerabilidade da minha rede")
    assert d["fonte"] == "rede_autorizada"
    assert "nmap" in d["resposta_pronta"]


def test_interpretacao_timeout_provedor():
    assert zi.TIMEOUT_PROVEDOR <= 6
    assert zi.TIMEOUT_PADRAO <= 8
    assert zi.ORDEM_PADRAO[:2] == ("nvidia", "groq")


def test_zeus_acoes_rede_contexto():
    import zeus_acoes
    for frase in ("Zeus as vulnerabilidade da minha rede",
                  "seguranca do meu wifi ta boa?"):
        r = zeus_acoes._rotear(frase)
        assert r and "nmap" in r, frase

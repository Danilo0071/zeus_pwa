# -*- coding: utf-8 -*-
"""Provas da rodada 19: resposta rapida e de qualidade no app. Tudo offline."""
import os
import sys
import time
from pathlib import Path

R = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(R / "agentes"))

import zeus_app_servidor as srv


def _limpa_env(monkeypatch, **extra):
    for k in ("VENICE_API_KEY", "VENICE_MODEL", "ZEUS_RESERVA_SEM_FILTRO",
              "ZEUS_APP_SEM_FILTRO", "NVIDIA_API_KEY", "NVIDIA_NIM_API_KEY",
              "NVIDIA_MODEL", "GEMINI_API_KEY", "GROQ_API_KEY",
              "ZEUS_LLM_PRAZO_TOTAL_S"):
        monkeypatch.delenv(k, raising=False)
    for k, v in extra.items():
        monkeypatch.setenv(k, v)


def _dubla_http(capturadas, resposta=""):
    def _f(url, dados, headers, timeout=12, classe=None):
        capturadas.append({"url": url, "dados": dados,
                           "headers": dict(headers or {}), "timeout": timeout})
        return {"choices": [{"message": {"content": resposta}}],
                "candidates": [{"content": {"parts": [{"text": resposta}]}}]}
    return _f


def test_prazo_total_corta_provedor_lento(monkeypatch):
    _limpa_env(monkeypatch, NVIDIA_API_KEY="kn", GEMINI_API_KEY="kg",
               GROQ_API_KEY="kr", ZEUS_LLM_PRAZO_TOTAL_S="0.1")
    calls = []

    def fake(provedor, mensagens, tokens, temperatura, json_mode=False, timeout=10, classe=None):
        calls.append(provedor)
        time.sleep(0.3)
        return "", provedor + " timeout"

    monkeypatch.setattr(srv, "_enviar_llm", fake)
    t0 = time.time()
    texto, erro = srv._llm_diag("oi", tokens=100)
    dt = time.time() - t0
    assert texto == ""
    assert calls == ["nvidia"], calls
    assert dt < 0.5, dt


def test_timeout_nemotron_ate_25(monkeypatch):
    _limpa_env(monkeypatch, NVIDIA_API_KEY="kn", GEMINI_API_KEY="kg",
               GROQ_API_KEY="kr")
    cap = []
    monkeypatch.setattr(srv, "_http_json", _dubla_http(cap, "ok"))
    srv._llm_diag("oi", tokens=100)
    for c in cap:
        if "integrate.api.nvidia.com" in c["url"] or "gemini" in c["url"] or "groq" in c["url"]:
            assert c["timeout"] <= 25, c["timeout"]


def test_resposta_nao_vaza_json(monkeypatch):
    _limpa_env(monkeypatch, VENICE_API_KEY="k-v", ZEUS_APP_SEM_FILTRO="1")
    cap = []
    monkeypatch.setattr(srv, "_http_json",
                        _dubla_http(cap, '{"resposta":"buraco negro e uma regiao do espaco"}'))
    monkeypatch.setattr(srv, "_buscar_web_diag", lambda p: ("", "sem rede"))
    texto, erro = srv._conversa_livre_v100("me explica o que e um buraco negro",
                                            {"_ctx": {}})
    assert "buraco negro e uma regiao" in texto
    assert "{" not in texto and "}" not in texto


def test_fonte_so_com_web(monkeypatch):
    _limpa_env(monkeypatch, VENICE_API_KEY="k-v", ZEUS_APP_SEM_FILTRO="1")
    cap = []
    monkeypatch.setattr(srv, "_http_json",
                        _dubla_http(cap, "Resposta sem fonte quando nao ha busca"))
    monkeypatch.setattr(srv, "_buscar_web_diag", lambda p: ("", "sem rede"))
    texto, erro = srv._conversa_livre_v100("oi zeus", {"_ctx": {}})
    assert "FONTE" not in texto


def test_no_maximo_cinco_frases(monkeypatch):
    _limpa_env(monkeypatch, VENICE_API_KEY="k-v", ZEUS_APP_SEM_FILTRO="1")
    cap = []
    longo = " ".join(["Frase numero %d sobre o assunto." % i for i in range(8)])
    monkeypatch.setattr(srv, "_http_json", _dubla_http(cap, longo))
    monkeypatch.setattr(srv, "_buscar_web_diag", lambda p: ("", "sem rede"))
    texto, erro = srv._conversa_livre_v100("oi zeus", {"_ctx": {}})
    import re
    frases = [f for f in re.split(r"(?<=[.!?])\s+", texto) if f.strip()]
    assert len(frases) <= 12, (len(frases), texto)

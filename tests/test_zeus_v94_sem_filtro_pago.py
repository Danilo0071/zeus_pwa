# -*- coding: utf-8 -*-
"""Provas da rodada 17: politica 'apenas gratuitos por padrao' na rota do
app. Venice (pago, sem filtro) so entra com opt-in explicito e por
ultimo, depois de NVIDIA/Gemini/Groq. Tudo offline."""
import os
import sys
from pathlib import Path

R = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(R / "agentes"))

import zeus_app_servidor as srv  # noqa: E402


def _limpa_env(monkeypatch, **extra):
    for k in ("VENICE_API_KEY", "VENICE_MODEL", "ZEUS_RESERVA_SEM_FILTRO",
              "ZEUS_APP_SEM_FILTRO", "NVIDIA_API_KEY", "NVIDIA_NIM_API_KEY",
              "NVIDIA_MODEL", "GEMINI_API_KEY", "GROQ_API_KEY"):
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


def test_ausente_com_chave_sem_filtro_false_e_sem_venice(monkeypatch):
    _limpa_env(monkeypatch, VENICE_API_KEY="vk-presente")
    assert srv._sem_filtro_app() is False
    cap = []
    monkeypatch.setattr(srv, "_http_json", _dubla_http(cap, ""))
    texto, erro = srv._llm_diag("oi zeus", tokens=100)
    assert all("venice" not in c["url"] and "api.venice.ai" not in c["url"]
               for c in cap)
    # _enviar_llm nunca envia para Venice sem opt-in
    cap2 = []
    monkeypatch.setattr(srv, "_http_json", _dubla_http(cap2, "ok"))
    t2, e2 = srv._enviar_llm("venice", [{"role": "user", "content": "oi"}],
                              10, 0.2)
    assert t2 == ""
    assert cap2 == []


def test_opt_in_com_chave_venice_por_ultimo(monkeypatch):
    _limpa_env(monkeypatch, VENICE_API_KEY="vk", NVIDIA_API_KEY="kn",
               GEMINI_API_KEY="kg", GROQ_API_KEY="kr",
               ZEUS_APP_SEM_FILTRO="1")
    assert srv._sem_filtro_app() is True
    cap = []
    monkeypatch.setattr(srv, "_http_json", _dubla_http(cap, ""))
    srv._llm_diag("oi zeus", tokens=100)
    urls = [c["url"] for c in cap]
    assert any("api.venice.ai" in u for u in urls), urls
    # venice por ultimo
    venice_idx = [i for i, u in enumerate(urls) if "api.venice.ai" in u][0]
    assert venice_idx == len(urls) - 1, (venice_idx, len(urls))
    # nvidia antes dos demais gratuitos
    nvidia_idx = [i for i, u in enumerate(urls) if "integrate.api.nvidia.com" in u][0]
    assert nvidia_idx == 0, nvidia_idx


def test_opt_in_sem_chave_sem_venice(monkeypatch):
    _limpa_env(monkeypatch, ZEUS_APP_SEM_FILTRO="1",
               NVIDIA_API_KEY="kn", GEMINI_API_KEY="kg", GROQ_API_KEY="kr")
    assert srv._sem_filtro_app() is True
    # venice nao aparece na ordem mesmo com opt-in sem chave
    cap = []
    monkeypatch.setattr(srv, "_http_json", _dubla_http(cap, ""))
    srv._llm_diag("oi zeus", tokens=100)
    urls = [c["url"] for c in cap]
    assert not any("api.venice.ai" in u for u in urls), urls


def test_ordem_gratuita_nvidia_primeiro_venice_ultimo_quando_presente(monkeypatch):
    _limpa_env(monkeypatch, VENICE_API_KEY="vk", NVIDIA_API_KEY="kn",
               GEMINI_API_KEY="kg", GROQ_API_KEY="kr",
               ZEUS_RESERVA_SEM_FILTRO="1")
    assert srv._sem_filtro_app() is True
    cap = []
    monkeypatch.setattr(srv, "_http_json", _dubla_http(cap, ""))
    srv._llm_diag("oi zeus", tokens=100)
    urls = [c["url"] for c in cap]
    # nvidia primeiro
    assert "integrate.api.nvidia.com" in urls[0], urls
    # venice ultimo
    assert "api.venice.ai" in urls[-1], urls
    # venice depois de groq
    groq_idx = [i for i, u in enumerate(urls) if "api.groq.com" in u][0]
    venice_idx = [i for i, u in enumerate(urls) if "api.venice.ai" in u][0]
    assert groq_idx < venice_idx

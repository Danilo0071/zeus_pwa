# -*- coding: utf-8 -*-
"""Provas da v100 (dono, 27/12 13:05: "Esta horrivel quero ele com resposta
como o musi responde e entende e evolua e sem filtro").

Tudo offline: transporte (`_http_json`) e busca (`_buscar_web_diag`)
dublados. O que se prova:
- cerebro sem filtro (Venice) e NVIDIA entram na frente; Gemini/Groq
  continuam como reserva;
- Venice liga por padrao (o dono pediu) e so sai com
  ZEUS_RESERVA_SEM_FILTRO=0;
- conversa vai como mensagens de verdade (system + historico + web) pro
  cerebro, com teto de tokens de gente (900), e a resposta e a do LLM,
  nao o `resposta_conversa` do JSON de intencao;
- busca com resultado tambem passa pelo cerebro, com o resultado no
  contexto, em vez de frase pronta.
"""
import os
import sys
from pathlib import Path

R = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(R / "agentes"))

import zeus_app_servidor as srv  # noqa: E402


def _limpa_env(monkeypatch, **extra):
    for k in ("VENICE_API_KEY", "VENICE_MODEL", "ZEUS_RESERVA_SEM_FILTRO",
              "NVIDIA_API_KEY", "NVIDIA_NIM_API_KEY", "NVIDIA_MODEL",
              "GEMINI_API_KEY", "GROQ_API_KEY"):
        monkeypatch.delenv(k, raising=False)
    for k, v in extra.items():
        monkeypatch.setenv(k, v)


def _dubla_http(capturadas, resposta="resposta do cerebro"):
    def _f(url, dados, headers, timeout=12):
        capturadas.append({"url": url, "dados": dados,
                           "headers": dict(headers or {}), "timeout": timeout})
        return {"choices": [{"message": {"content": resposta}}],
                "candidates": [{"content": {"parts": [{"text": resposta}]}}]}
    return _f


def test_venice_e_o_primeiro_por_padrao(monkeypatch):
    _limpa_env(monkeypatch, VENICE_API_KEY="k-v", GROQ_API_KEY="k-g")
    cap = []
    monkeypatch.setattr(srv, "_http_json", _dubla_http(cap, "fala livre"))
    texto, erro = srv._llm_diag("oi zeus", tokens=900)
    assert erro == ""
    assert texto == "fala livre"
    assert len(cap) == 1
    assert "api.venice.ai" in cap[0]["url"]
    assert cap[0]["dados"]["max_tokens"] == 900
    assert cap[0]["headers"].get("Authorization") == "Bearer k-v"


def test_reserva_sem_filtro_zero_desliga_venice(monkeypatch):
    _limpa_env(monkeypatch, VENICE_API_KEY="k-v", GROQ_API_KEY="k-g",
               ZEUS_RESERVA_SEM_FILTRO="0")
    cap = []
    monkeypatch.setattr(srv, "_http_json", _dubla_http(cap, "pela reserva"))
    texto, erro = srv._llm_diag("oi", tokens=200)
    assert texto == "pela reserva"
    assert all("venice" not in c["url"] for c in cap)
    assert "api.groq.com" in cap[0]["url"]


def test_sem_venice_cai_na_nvidia(monkeypatch):
    _limpa_env(monkeypatch, NVIDIA_API_KEY="k-n", GROQ_API_KEY="k-g")
    cap = []
    monkeypatch.setattr(srv, "_http_json", _dubla_http(cap, "nvidia responde"))
    texto, erro = srv._llm_diag("oi", tokens=300)
    assert texto == "nvidia responde"
    assert "integrate.api.nvidia.com" in cap[0]["url"]
    assert cap[0]["headers"].get("Authorization") == "Bearer k-n"


def test_conversa_livre_manda_historico_e_web(monkeypatch):
    _limpa_env(monkeypatch, VENICE_API_KEY="k-v")
    cap = []
    monkeypatch.setattr(srv, "_http_json", _dubla_http(cap, "cotacao agora e X"))
    monkeypatch.setattr(srv, "_buscar_web_diag",
                        lambda p: ("Bitcoin a US$ 90 mil hoje. FONTE: exemplo.com", ""))
    texto, erro = srv._conversa_livre_v100(
        "qual a cotacao do bitcoin hoje",
        {"_ctx": {"ultimas": [{"de": "user", "texto": "oi zeus"}]}})
    assert erro == ""
    assert "cotacao agora e X" in texto
    msgs = cap[0]["dados"]["messages"]
    assert msgs[0]["role"] == "system"
    assert "Zeus" in msgs[0]["content"]
    assert any(m["role"] == "user" and m["content"] == "oi zeus" for m in msgs[1:])
    ultima = msgs[-1]["content"]
    assert "cotacao do bitcoin" in ultima
    assert "Contexto da busca na web" in ultima
    assert "exemplo.com" in ultima
    assert cap[0]["dados"]["max_tokens"] == 900


def test_conversa_do_app_usa_texto_livre_nao_json(monkeypatch):
    _limpa_env(monkeypatch, VENICE_API_KEY="k-v")
    cap = []
    monkeypatch.setattr(srv, "_http_json",
                        _dubla_http(cap, "buraco negro e uma regiao onde a gravidade nao deixa nada escapar"))
    monkeypatch.setattr(srv, "_buscar_web_diag", lambda p: ("", "sem rede"))
    r = srv._executar_passo_v83(
        "conversa", "me explica o que e um buraco negro", {},
        {"resposta_conversa": "frase pronta do json", "entidades": {}})
    assert r["resposta"].startswith("buraco negro e uma regiao")
    assert "frase pronta do json" not in r["resposta"]
    assert isinstance(cap[0]["dados"]["messages"], list)
    assert cap[0]["dados"]["messages"][0]["role"] == "system"


def test_busca_com_resultado_passa_pelo_cerebro_com_a_fonte(monkeypatch):
    _limpa_env(monkeypatch, VENICE_API_KEY="k-v")
    cap = []
    monkeypatch.setattr(srv, "_http_json",
                        _dubla_http(cap, "O real venceu ontem; quem conta e a fonte exemplo.com"))
    monkeypatch.setattr(srv, "_buscar_web_diag",
                        lambda p: ("Cotacao fechou em alta. FONTE: exemplo.com", ""))
    r = srv._executar_passo_v83("busca", "como fechou o dolar hoje", {}, {})
    assert "venceu ontem" in r["resposta"]
    usuario = cap[0]["dados"]["messages"][-1]["content"]
    assert "Resultado da busca" in usuario
    assert "exemplo.com" in usuario

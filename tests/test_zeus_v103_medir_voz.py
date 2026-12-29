# -*- coding: utf-8 -*-
"""Provas da v103: medicao por etapa da voz (interaction_id)."""
import hashlib
import io
import json
import os
import time
import urllib.error
import urllib.request

import pytest

import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "agentes"))
import zeus_app_servidor as srv


def _limpa(monkeypatch, **extra):
    for k in ("ZEUS_STT_TIMEOUT_S", "ZEUS_ENTENDIMENTO_TIMEOUT_S",
              "ZEUS_WEB_TIMEOUT_S"):
        monkeypatch.delenv(k, raising=False)
    for k, v in extra.items():
        monkeypatch.setenv(k, v)
    monkeypatch.setenv("GROQ_API_KEY", "k-g")


def test_stt_span_ok(monkeypatch, capsys):
    _limpa(monkeypatch, ZEUS_STT_TIMEOUT_S="5")

    class Resp:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self):
            return b'{"text": "ola"}'

    monkeypatch.setattr(urllib.request, "urlopen",
                       lambda req, timeout=None: Resp())
    srv._STT_CACHE.clear()
    iid = "stt-span-ok"
    texto = srv.transcrever(b"x" * 2000, interaction_id=iid)
    assert texto == "ola"
    out = capsys.readouterr().out
    assert '"interaction_id":"%s"' % iid in out
    assert '"etapa":"stt"' in out
    assert '"resultado":"ok"' in out
    assert '"elapsed_ms"' in out


def test_stt_cache_span(monkeypatch, capsys):
    _limpa(monkeypatch, ZEUS_STT_TIMEOUT_S="5")
    srv._STT_CACHE.clear()
    audio = b"y" * 2000
    h = hashlib.sha256(audio).hexdigest()
    srv._STT_CACHE[h] = (time.time(), "em cache")
    iid = "stt-cache"
    texto = srv.transcrever(audio, interaction_id=iid)
    assert texto == "em cache"
    out = capsys.readouterr().out
    assert '"etapa":"stt"' in out
    assert '"resultado":"cache"' in out


def test_stt_erro_nao_final_loga_http(monkeypatch, capsys):
    _limpa(monkeypatch, ZEUS_STT_TIMEOUT_S="5")

    def fake(req, timeout=None):
        raise urllib.error.HTTPError("u", 429, "rate", {}, io.BytesIO(b"{}"))

    monkeypatch.setattr(urllib.request, "urlopen", fake)
    srv._STT_CACHE.clear()
    iid = "stt-erro-429"
    texto = srv.transcrever(b"z" * 2000, final=False, interaction_id=iid)
    assert texto == ""
    out = capsys.readouterr().out
    assert '"etapa":"stt"' in out
    assert '"resultado":"erro"' in out
    assert '"http_code":429' in out


def test_stt_teto_corta(monkeypatch, capsys):
    _limpa(monkeypatch, ZEUS_STT_TIMEOUT_S="0.1")

    def fake(req, timeout=None):
        time.sleep(1.0)
        raise TimeoutError("lento")

    monkeypatch.setattr(urllib.request, "urlopen", fake)
    srv._STT_CACHE.clear()
    iid = "stt-teto"
    inicio = time.monotonic()
    with pytest.raises(RuntimeError):
        srv.transcrever(b"w" * 2000, final=True, interaction_id=iid)
    assert time.monotonic() - inicio < 0.5
    out = capsys.readouterr().out
    assert '"resultado":"timeout"' in out


def test_tts_cache_span(monkeypatch, capsys):
    srv._TTS_CACHE.clear()
    iid = "tts-cache"
    chave = hashlib.sha256(("v67-antonio|" + "ola").encode()).hexdigest()
    srv._TTS_CACHE[chave] = b"audio-cache"
    audio = srv.sintetizar_jarvis("ola", interaction_id=iid)
    assert audio == b"audio-cache"
    out = capsys.readouterr().out
    assert '"etapa":"tts_cache"' in out
    assert '"resultado":"cache"' in out


def test_entendimento_teto_corta(monkeypatch, capsys):
    _limpa(monkeypatch, ZEUS_ENTENDIMENTO_TIMEOUT_S="0.1")

    def lento(*a, **k):
        time.sleep(1.0)
        return {"resposta": "ok", "acao": "x"}

    monkeypatch.setattr(srv, "_entender_e_executar_impl", lento)
    iid = "ent-teto"
    inicio = time.monotonic()
    resp = srv.entender_e_executar("oi", interaction_id=iid)
    assert time.monotonic() - inicio < 0.5
    assert resp["acao"] == "timeout"
    out = capsys.readouterr().out
    assert '"etapa":"conversa_entendimento"' in out
    assert '"resultado":"timeout"' in out


def test_interaction_id_gerado_local():
    iid = srv._nova_interaction_id()
    assert iid.startswith("local-")
    assert len(iid) > 8

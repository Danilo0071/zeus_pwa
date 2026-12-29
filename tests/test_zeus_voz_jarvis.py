# -*- coding: utf-8 -*-
"""v104: voz mais perto do Jarvis (Homem de Ferro), 100% gratuita.

Alvo do dono: masculino, britanico, calmo, formal, pausas curtas, tom
levemente seco e confiante, ritmo um pouco mais lento que o normal.
Motor atual: edge-tts (gratuito, sem chave). Vozes gratuitas testadas
em 29/12:
  * pt-BR-AntonioNeural (unico homem pt-BR) 1o byte ~1,1-1,8s
  * en-GB-OliverNeural 1o byte ~1,1s, mas voz feita para ingles
  * en-US-AndrewMultilingualNeural falou pt-BR, porem 7s/14s (lag)
  * en-AU-WilliamMultilingualNeural falou pt-BR, 1o byte ~1,7s (sotaque AU)
Padrao escolhido: pt-BR-AntonioNeural com pitch -10Hz e rate -8%.
Tudo configuravel por ambiente (ZEUS_TTS_VOZ / _PITCH / _RATE / _VOLUME).
"""
import os
import re
import subprocess
import sys
import time
from pathlib import Path

import pytest

R = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(R / "agentes"))

import zeus_app_servidor as srv  # noqa: E402


def test_voz_padrao_e_prosodia_jarvis_gratuita():
    assert srv.VOZ_JARVIS == "pt-BR-AntonioNeural"
    assert srv.PROSODIA_JARVIS == {"pitch": "-10Hz", "rate": "-8%",
                                   "volume": "+0%"}
    p = srv.PROSODIA_JARVIS
    assert re.fullmatch(r"[+-]\d+Hz", p["pitch"])
    assert re.fullmatch(r"[+-]\d+%", p["rate"])
    assert re.fullmatch(r"[+-]\d+%", p["volume"])
    # ritmo um pouco mais lento que o normal (rate negativo)
    assert int(p["rate"][:-1]) < 0
    # sem chave/servico pago no caminho do TTS
    src = (R / "agentes" / "zeus_app_servidor.py").read_text(encoding="utf-8")
    assert "elevenlabs" not in src.lower()
    assert "import edge_tts" in src


def test_tts_env_valida_e_rejeita_lixo(monkeypatch):
    monkeypatch.setenv("ZEUS_TTS_PITCH", "-12Hz")
    assert srv._tts_env("ZEUS_TTS_PITCH", "-10Hz", r"[+-]\d+Hz") == "-12Hz"
    monkeypatch.setenv("ZEUS_TTS_PITCH", "grave")
    assert srv._tts_env("ZEUS_TTS_PITCH", "-10Hz", r"[+-]\d+Hz") == "-10Hz"
    monkeypatch.setenv("ZEUS_TTS_RATE", "+250dB")
    assert srv._tts_env("ZEUS_TTS_RATE", "-8%", r"[+-]\d+%") == "-8%"


def test_config_por_ambiente_em_processo_novo():
    env = dict(os.environ)
    env.update({
        "ZEUS_TTS_VOZ": "en-GB-OliverNeural",
        "ZEUS_TTS_PITCH": "-6Hz",
        "ZEUS_TTS_RATE": "-10%",
        "ZEUS_TTS_VOLUME": "+0%",
        "PYTHONPATH": str(R / "agentes"),
    })
    r = subprocess.run(
        [sys.executable, "-c",
         "import zeus_app_servidor as s; print(s.VOZ_JARVIS, s.PROSODIA_JARVIS)"],
        env=env, capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stderr
    assert "en-GB-OliverNeural" in r.stdout
    assert "'pitch': '-6Hz'" in r.stdout
    assert "'rate': '-10%'" in r.stdout


def test_sintetizar_usa_voz_e_prosodia_configuradas(monkeypatch):
    chamadas = []

    class _FakeCommunicate:
        def __init__(self, texto, voz, **pros):
            chamadas.append((texto, voz, dict(pros)))

        async def stream(self):
            yield {"type": "audio", "data": b"ID3" + b"x" * 2000}

    import types
    fake = types.ModuleType("edge_tts")
    fake.Communicate = _FakeCommunicate
    monkeypatch.setitem(sys.modules, "edge_tts", fake)
    monkeypatch.setattr(srv, "_tts_esperar_vez", lambda prioridade=False: None)
    srv._TTS_CACHE.clear()
    audio = srv.sintetizar_jarvis("ola, Danilo", interaction_id="tts-jarvis")
    assert audio.startswith(b"ID3")
    assert chamadas, "edge_tts.Communicate nao foi chamado"
    _texto, voz, pros = chamadas[0]
    assert voz == srv.VOZ_JARVIS
    assert pros == srv.PROSODIA_JARVIS


def test_tts_falha_com_prazo_total_curto(monkeypatch):
    """Servico gratis fora do ar: 3 tentativas nao podem prender a fala."""
    class _FalhaCommunicate:
        def __init__(self, *a, **k):
            pass

        async def stream(self):
            raise RuntimeError("NoAudioReceived")
            yield {}  # pragma: no cover

    import types
    fake = types.ModuleType("edge_tts")
    fake.Communicate = _FalhaCommunicate
    monkeypatch.setitem(sys.modules, "edge_tts", fake)
    monkeypatch.setattr(srv, "_tts_esperar_vez", lambda prioridade=False: None)
    monkeypatch.setenv("ZEUS_TTS_PRAZO_S", "0.3")
    srv._TTS_CACHE.clear()
    t0 = time.monotonic()
    with pytest.raises(RuntimeError):
        srv.sintetizar_jarvis("ola", interaction_id="tts-falha")
    decorrido = time.monotonic() - t0
    assert decorrido < 2.0, "TTS falhou mas prendeu %.2fs" % decorrido


def test_falha_de_tts_mantem_texto_e_aviso_honesto():
    js = (R / "zeus-app-fix.js").read_text(encoding="utf-8", errors="ignore")
    # resposta entra na bolha antes de pedir a voz
    assert "bolha('zeus',respNatural);" in js
    assert "bolha('zeus',honesto); falarJarvis(honesto);" in js
    # aviso de falha da voz nao some por throttle longo
    trecho = js[js.index("function avisarFalhaVoz("):]
    assert "texto na tela (voz indisponivel)" in trecho[:400]
    assert "agora-ultimaFalhaVozTs<6000" in trecho[:400]
    assert "A resposta esta escrita aqui em cima" in js

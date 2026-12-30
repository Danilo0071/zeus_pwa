# -*- coding: utf-8 -*-
"""v107: prova que a voz do Zeus tem um som por vez, fila em ordem,
fala nova cancela a antiga e volume de celular.

Sintomas do dono no PWA (iPhone):
  1) atraso grande ate a fala comecar;
  2) vozes sobrepostas/encavaladas;
  3) fala atrasada em relacao ao texto;
  4) volume muito baixo.

O harness Node (voz_player_harness.js) executa o zeus-app-fix.js de
verdade, com DOM/audio/fetch dublados, e mede:
  * um unico elemento de audio (nunca um Audio novo por pedaco);
  * cada pedaco toca so depois do anterior terminar, na ordem pedida;
  * volume=1 e muted=false em todo play;
  * resposta nova pausa/limpa o som antigo ANTES de tocar o novo;
  * pedaco antigo ainda em download nunca toca depois da fala nova.
No servidor, prova que o TTS aplica ganho real de volume (ffmpeg) e,
sem ffmpeg no host, sobe o volume na sintese gratuita (+100%).
"""
import json
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest

R = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(R / "agentes"))

import zeus_app_servidor as srv  # noqa: E402


def _node():
    exe = shutil.which("node")
    if not exe:
        pytest.skip("node nao disponivel para o harness de audio")
    return exe


def test_player_unico_sem_sobreposicao_e_fala_nova_cancela():
    r = subprocess.run([_node(), str(R / "tests" / "voz_player_harness.js")],
                       cwd=str(R), capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, "harness falhou:\n%s\n%s" % (r.stdout, r.stderr)
    linhas = [l for l in r.stdout.splitlines() if l.strip()]
    data = json.loads(linhas[-1])
    assert data.get("ok") is True, data
    # 1) fila: >=3 pedacos, todos tocados uma vez, na ordem dos pedidos
    assert data["r1"]["pedacos"] >= 3
    assert data["r1"]["plays"] == data["r1"]["pedacos"]
    # 2) fala nova cancelou a que estava tocando antes do som novo
    assert data["r2"]["parouAntes"] is True
    # 3) fala antiga em voo (download lento) nunca tocou
    assert data["r3"]["tocouSoNova"] is True
    assert data["warnings"] == [], data["warnings"]


def test_cliente_usa_player_unico_e_marca_fala_nova():
    js = (R / "zeus-app-fix.js").read_text(encoding="utf-8", errors="ignore")
    assert "function obterVozPlayer()" in js
    assert "var a=obterVozPlayer();" in js
    assert "var a=document.getElementById('vozPlayer')||new Audio()" not in js
    assert "u.__zeusNovaFala=true" in js
    assert "if(u&&u.__zeusNovaFala)interromperFalaAtual();" in js
    assert "function interromperFalaAtual()" in js
    assert "estaTentativa===playerSeqGlobal" in js
    # pedido novo invalida a espera do pedido antigo (nao fala resposta velha)
    assert "conversaSeqAtual" in js
    assert "/conversa/descartar" in js


def test_servidor_aplica_ganho_de_volume_antes_do_cache(monkeypatch):
    chamadas = []
    audio_original = b"ID3" + b"\x00" * 2000
    audio_forte = b"ID3" + b"\x01" * 2500

    class _FakeCommunicate:
        def __init__(self, texto, voz, **pros):
            pass

        async def stream(self):
            yield {"type": "audio", "data": audio_original}

    import types
    fake = types.ModuleType("edge_tts")
    fake.Communicate = _FakeCommunicate
    monkeypatch.setitem(sys.modules, "edge_tts", fake)
    monkeypatch.setattr(srv, "_tts_esperar_vez", lambda prioridade=False: None)
    monkeypatch.setattr(srv, "_levantar_volume",
                        lambda a: chamadas.append(a) or audio_forte)
    monkeypatch.setattr(srv, "_tem_ffmpeg", lambda: True)
    srv._TTS_CACHE.clear()
    texto = "ganho de volume v107 " + str(time.time_ns())
    audio = srv.sintetizar_jarvis(texto, interaction_id="tts-ganho")
    assert audio == audio_forte
    assert chamadas, "o ganho de volume nao rodou no TTS"
    # cache guarda o audio ja com ganho (nao perde volume no 2o pedido)
    assert srv.sintetizar_jarvis(texto, interaction_id="tts-ganho-2") == audio_forte
    assert len(chamadas) == 1


def test_sem_ffmpeg_sobe_o_volume_na_sintese_gratuita(monkeypatch):
    capturado = []

    class _FakeCommunicate:
        def __init__(self, texto, voz, **pros):
            capturado.append(dict(pros))

        async def stream(self):
            yield {"type": "audio", "data": b"ID3" + b"\x00" * 2000}

    import types
    fake = types.ModuleType("edge_tts")
    fake.Communicate = _FakeCommunicate
    monkeypatch.setitem(sys.modules, "edge_tts", fake)
    monkeypatch.setattr(srv, "_tts_esperar_vez", lambda prioridade=False: None)
    monkeypatch.setattr(srv, "_levantar_volume", lambda a: a)
    monkeypatch.setattr(srv, "_tem_ffmpeg", lambda: False)
    srv._TTS_CACHE.clear()
    srv._sintetizar_jarvis_sem_cache("volume sem ffmpeg " + str(time.time_ns()),
                                     prioridade=True, interaction_id="tts-sem-ff")
    assert capturado
    assert capturado[0]["volume"] == "+100%"


def test_ffmpeg_levanta_o_volume_de_verdade():
    exe = shutil.which("ffmpeg")
    if not exe:
        pytest.skip("ffmpeg nao disponivel no host")
    # 1s de senoide bem baixa em MP3, como a voz saindo em volume +0%
    quieto = subprocess.run(
        [exe, "-v", "error", "-f", "lavfi", "-i", "sine=frequency=440:duration=1",
         "-filter:a", "volume=0.05", "-ar", "24000", "-b:a", "64k",
         "-f", "mp3", "pipe:1"],
        capture_output=True, timeout=15)
    assert quieto.returncode == 0 and len(quieto.stdout) > 1000, quieto.stderr
    forte = srv._levantar_volume(quieto.stdout)
    assert len(forte) > 1000

    def volume_medio(mp3):
        p = subprocess.run(
            [exe, "-hide_banner", "-i", "pipe:0", "-af", "volumedetect",
             "-f", "null", "-"], input=mp3, capture_output=True, timeout=15)
        m = re.search(r"mean_volume:\s*(-?[\d.]+)\s*dB", p.stderr.decode("utf-8", "ignore"))
        assert m, p.stderr.decode("utf-8", "ignore")[-400:]
        return float(m.group(1))

    antes = volume_medio(quieto.stdout)
    depois = volume_medio(forte)
    assert depois >= antes + 5.0, "ganho insuficiente: %.1f -> %.1f dB" % (antes, depois)

"""Prova estática da voz em segundo plano do Zeus (casca PWA, zero trader)."""
import pathlib, re
ROOT = pathlib.Path(__file__).resolve().parents[1]
JS = (ROOT / "zeus-voz-background.js").read_text(encoding="utf-8")
SW = (ROOT / "zeus-sw.js").read_text(encoding="utf-8")
HTML = (ROOT / "zeus-app.html").read_text(encoding="utf-8")

def test_casca_carrega_voz_background():
    assert 'src="./zeus-voz-background.js"' in HTML

def test_wake_word_zeus_ptbr():
    assert r"\bzeus\b" in JS and 'rec.lang = "pt-BR"' in JS
    assert "rec.continuous = true" in JS and "interimResults = true" in JS

def test_mediasession_tela_bloqueada():
    assert "MediaMetadata" in JS
    for a in ('"play"', '"pause"', '"stop"'):
        assert f"setActionHandler({a}" in JS

def test_wake_lock_e_retomada():
    assert 'wakeLock.request("screen")' in JS
    for ev in ("visibilitychange", "pageshow", "focus"):
        assert ev in JS

def test_keepalive_audio_loop():
    assert "keepalive.loop = true" in JS and "silentWavUrl" in JS

def test_service_worker_registrado_e_notifica():
    assert 'serviceWorker.register("./zeus-sw.js")' in JS
    assert "showNotification" in SW and "notificationclick" in SW
    assert "skipWaiting" in SW and "clients.claim" in SW

def test_comando_nao_se_perde():
    assert "zeusVozFila" in JS and "zeus:voice-transcript" in JS
    assert "postMessage" in JS

def test_limite_ios_honesto_no_texto():
    assert "microfone em segundo plano é limitado pelo iOS" in JS
    assert "NÃO acessa microfone" in SW

def test_zero_trader():
    for proibido in ("binance", "kill-switch", "ordem", "stop_loss", "leverage"):
        assert proibido not in JS.lower() and proibido not in SW.lower()

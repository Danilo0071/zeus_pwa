import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from agentes import zeus_ruview as rv


def test_ws_lan_porta_mais_um():
    assert rv.url_ws("http://192.168.0.50:3000") == \
        "ws://192.168.0.50:3001/ws/sensing"


def test_ws_https_vira_wss_mesma_porta_com_token():
    assert rv.url_ws("https://ruview.exemplo.com", token="abc") == \
        "wss://ruview.exemplo.com/ws/sensing?token=abc"


def test_ws_explicito_respeitado():
    assert rv.url_ws("http://x:3000", "ws://y:9000/ws/sensing") == \
        "ws://y:9000/ws/sensing"


def test_sem_url_sem_inventar():
    r = rv.responder("abre o ruview", server_url="", token="")
    assert "iPhone não lê CSI" in r and "ESP32-S3" in r


def test_conversa_normal_passa():
    assert rv.responder("qual a capital da Franca?", server_url="") is None


def test_status_ok_e_token_nao_ecoado():
    def fake_get(url, token=""):
        if url.endswith("/health"):
            return 200, {"status": "ok", "source": "esp32"}
        assert token == "segredo"
        return 200, {"presence": True, "person_count": 1}
    st = rv.status("http://192.168.0.50:3000", "segredo", _get=fake_get)
    assert st["ok"] and st["latest"]["person_count"] == 1
    r = rv.responder("quem ta na sala pelo wifi?",
                     server_url="http://192.168.0.50:3000", token="segredo",
                     _status=lambda u, t: st)
    assert "segredo" not in r and "respondendo" in r


def test_html_canvas_ws():
    h = rv.html_ao_vivo("http://192.168.0.50:3000")
    assert "rv-canvas" in h and "ws://192.168.0.50:3001/ws/sensing" in h

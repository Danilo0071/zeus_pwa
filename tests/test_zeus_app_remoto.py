import pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "agentes"))
from zeus_app_servidor import executar_comando
ROOT = pathlib.Path(__file__).resolve().parents[1]
PREVIA = (ROOT / "zeus-previa.html").read_text(errors="ignore")

def test_avatar_centralizado_igual_muse():
    assert "width:168px !important;height:168px" in PREVIA
    assert "margin:58px auto 0" in PREVIA
    assert "object-position:50% 50% !important" in PREVIA

def test_voz_nativa_cai_na_previa_validada_com_barge_in():
    assert "__zeusNativoFix" in PREVIA
    assert "window.__zeusTest.respondTo(texto)" in PREVIA
    assert "if(speaking)stopSpeaking()" in PREVIA  # barge-in da previa

def test_chaveiro_responde():
    assert "chaveiro|chave|fechadura" in PREVIA
    assert "Chaveiro Aelson" in PREVIA and "98884-5129" in PREVIA

def test_spotify_servidor_comando_real():
    chamadas = []
    r = executar_comando("toca Amado Batista no Spotify",
                         lambda a, arg: chamadas.append((a, arg)) or "Tocando")
    assert r["acao"] == "spotify_tocar" and chamadas and r["resposta"] == "Tocando"
    assert executar_comando("pausa o Spotify", lambda a, arg: "Pausei")["acao"] == "spotify_pausar"

def test_sem_wifi_no_menu():
    assert "#wifiRow" in PREVIA and "display:none !important" in PREVIA

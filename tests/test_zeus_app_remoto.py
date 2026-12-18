import pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "agentes"))
from zeus_app_servidor import executar_comando, status_conectores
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

def test_conectores_status_real_por_chave():
    env={"SPOTIFY_CLIENT_ID":"x","SPOTIFY_CLIENT_SECRET":"x","SPOTIFY_REFRESH_TOKEN":"x","TAVILY_API_KEY":"x"}
    st={i["id"]:i["conectado"] for i in status_conectores(env)}
    assert st["spotify"] and st["tavily"] and st["clima"] and not st["github"]

def test_spotify_sem_redirect_toca_dentro_zeus():
    assert 'href="https://open.spotify.com/"' not in PREVIA
    assert "__zeusServidor" in PREVIA and "spConnPlay" in PREVIA
    assert "ZEUS_APP_TOKEN" not in PREVIA  # segredo nunca na pagina publica

def test_relogio_data_conectado_e_responde():
    st={i["id"]:i["conectado"] for i in status_conectores({})}
    assert st["relogio"] and st["clima"]
    assert executar_comando("que horas sao")["acao"]=="relogio"
    assert "Relógio / data" in PREVIA

def test_trade_real_painel_sem_valores_previa():
    assert "painel/snapshot.json" in PREVIA and "__zeusTradeReal" in PREVIA
    assert "ATOM LONG" not in PREVIA and "4.689,27" not in PREVIA
    assert "valores da prévia" not in PREVIA

def test_voz_unica_jarvis_sem_segunda_voz():
    assert "__zeusVozUnica" in PREVIA
    assert "/tts" in PREVIA and "sem-voz-masculina" in PREVIA
    assert "u.pitch=0.72" in PREVIA
    # dinamico nunca cai em voz feminina/desconhecida
    assert "pickVoiceAnyPt" not in PREVIA.split("__zeusVozUnica")[1]

def test_tts_servidor_antonio_grave():
    import zeus_app_servidor as srv
    assert srv.VOZ_JARVIS == "pt-BR-AntonioNeural"
    assert srv.PROSODIA_JARVIS == {"pitch": "-16Hz", "rate": "-6%", "volume": "+0%"}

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

def test_pareamento_codigo_temporario_uso_unico(tmp_path, monkeypatch):
    import zeus_app_servidor as srv
    monkeypatch.setenv("ZEUS_APP_TOKENS_FILE", str(tmp_path / "tokens.json"))
    srv._TOKENS_HASH.clear()
    codigo = srv.gerar_codigo_pareamento()
    assert len(codigo) == 6 and codigo.isdigit()
    assert srv.parear("000000" if codigo != "000000" else "111111") is None
    token = srv.parear(codigo)
    assert token and srv.token_valido(token)
    assert srv.parear(codigo) is None  # uso unico
    assert not srv.token_valido("errado")
    # so hash no disco, nunca o token
    assert token not in (tmp_path / "tokens.json").read_text()

def test_pareamento_expira_e_trava_tentativas(tmp_path, monkeypatch):
    import zeus_app_servidor as srv
    monkeypatch.setenv("ZEUS_APP_TOKENS_FILE", str(tmp_path / "t.json"))
    codigo = srv.gerar_codigo_pareamento()
    srv._PAREAR["expira"] = 0
    assert srv.parear(codigo) is None
    codigo = srv.gerar_codigo_pareamento()
    for _ in range(srv.CODIGO_MAX_TENTATIVAS + 1):
        srv.parear("xxxxxx")
    assert srv.parear(codigo) is None

def test_hook_bot_pareamento_sem_tocar_trader():
    bot = (ROOT / "bot_telegram_loop.py").read_text(errors="ignore")
    assert "_ligar_app_zeus()" in bot
    assert "gerar_codigo_pareamento" in bot
    assert "sem SERVER_PORT" in bot
    assert "ZEUS_APP_TOKEN/SERVER_PORT" not in bot
    js = (ROOT / "zeus-pareamento.js").read_text(errors="ignore")
    assert "/parear" in js and "zeusAppToken" in js
    assert "ZEUS_APP_TOKEN" not in js

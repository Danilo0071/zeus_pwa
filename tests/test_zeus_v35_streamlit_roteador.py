"""v35 limpa no Streamlit com o roteador novo todo (Danilo 30/12 19:54).

Textual de proposito: prova a ligacao sem importar o app gigante.
"""
import pathlib

R = pathlib.Path(__file__).resolve().parents[1]
APP = (R / "app.py").read_text(errors="ignore")
FIX = (R / "zeus-app-fix.js").read_text(errors="ignore")
COMP = (R / "zeus_v35_componente" / "index.html").read_text(errors="ignore")
GUARD = (R / "agentes" / "zeus_cerebro_guard.py").read_text(errors="ignore")


def test_componente_bidirecional_sem_chave():
    assert "streamlit:componentReady" in COMP
    assert "streamlit:setComponentValue" in COMP
    assert "zeus:pergunta" in COMP and "zeus:resposta" in COMP
    assert "streamlit=1" in COMP
    for segredo in ("NVIDIA_API_KEY", "GROQ_API_KEY", "GEMINI_API_KEY"):
        assert segredo not in COMP


def test_app_roda_roteador_do_servidor():
    assert "declare_component" in APP
    assert "zeus_v35_componente" in APP
    assert "from agentes.zeus_app_servidor import" in APP
    assert "entender_e_executar" in APP
    # chaves so Secrets -> processo, nunca pra pagina
    assert "st.secrets.get(_nome_v35)" in APP
    # nunca vazar JSON de ferramenta
    assert '"ferramenta" in _resp_v35' in APP


def test_previa_modo_streamlit_sem_codigo():
    assert "modoStreamlit" in FIX
    assert "conversaStreamlit" in FIX
    assert "zeus:pergunta" in FIX and "zeus:resposta" in FIX
    # voz do aparelho no Streamlit, sem TTS com token vazio
    assert "if(!pareado()||modoStreamlit())" in FIX


def test_ordem_das_inteligencias():
    assert 'return ["nvidia", "groq", "gemini", "heretic"]' in GUARD
    assert 'return ["groq", "nvidia", "gemini", "heretic"]' in GUARD
    assert 'return ["gemini", "nvidia", "groq", "heretic"]' in GUARD
    assert "nemotron-3-ultra-550b-a55b" in GUARD

# -*- coding: utf-8 -*-
"""v35 Streamlit: conversa fora do rerun (Danilo 30/12 20:35).
Commit da ponte fazia o Streamlit Cloud puxar codigo e matar a
pergunta longa. A v35 chama /conversa direto no servidor do bot com
token curto so-conversa cunhado pelo app.py; config desliga watcher."""
import pathlib
R = pathlib.Path(__file__).resolve().parent.parent
FIX = (R / "zeus-app-fix.js").read_text(encoding="utf-8", errors="ignore")
SRV = (R / "agentes/zeus_app_servidor.py").read_text(encoding="utf-8", errors="ignore")
APP = (R / "app.py").read_text(encoding="utf-8", errors="ignore")
COMP = (R / "zeus_v35_componente/index.html").read_text(encoding="utf-8", errors="ignore")
CFG = (R / ".streamlit/config.toml").read_text(encoding="utf-8", errors="ignore")

def test_cliente_direto_com_token_curto():
    assert "zeus:token" in FIX and "_tokenStreamlit" in FIX
    # com token, nao desvia pra ponte do Streamlit
    assert "if(modoStreamlit()&&!_tokenStreamlit)" in FIX
    assert "zeus:token" in COMP and "conversa_token" in COMP
    assert "zeus-streamlit-conversa|" in APP and "st1.%d.%s" in APP

def test_servidor_escopo_minimo():
    assert "def token_streamlit_valido" in SRV
    assert '_escopo_st = (self.path == "/conversa"' in SRV
    assert "_spotify_req = None if _escopo_st" in SRV
    assert "_somente_conversa()" in SRV
    assert '"/conversa/pronto", "/conversa/descartar"' in SRV

def test_config_sem_watcher():
    assert "runOnSave = false" in CFG
    assert 'fileWatcherType = "none"' in CFG

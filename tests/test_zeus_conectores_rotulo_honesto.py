# -*- coding: utf-8 -*-
"""Item 31: rotulo honesto dos conectores (rotulo x acao real), sobre v35."""
import pathlib, sys
ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "agentes"))
from zeus_app_servidor import CATALOGO, status_conectores

JS = (ROOT / "zeus-app-fix.js").read_text(encoding="utf-8")

APP = {"spotify", "tavily", "clima", "relogio", "telegram", "binance_demo",
       "google", "discord", "facebook", "notion", "gitlab", "strava", "x",
       "mercado_livre", "slack"}  # slack tem acao no app: OAuth oficial v29/v34
INTERNO = {"github", "memoria_b2", "r2", "gemini", "groq"}
NENHUMA = {"whatsapp", "tiktok", "linkedin", "ze_delivery"}


def test_catalogo_24_com_acao_classificada():
    ids = {c[0] for c in CATALOGO}
    assert len(CATALOGO) == 24 and len(ids) == 24
    mapa = {c[0]: c[3] for c in CATALOGO}
    assert {k for k, v in mapa.items() if v == "app"} == APP
    assert {k for k, v in mapa.items() if v == "interno"} == INTERNO
    assert {k for k, v in mapa.items() if v == "nenhuma"} == NENHUMA
    assert APP | INTERNO | NENHUMA == ids
    assert (len(APP), len(INTERNO), len(NENHUMA)) == (15, 5, 4)


def test_sem_chave_publicos_conectados_resto_nao_configurado():
    itens = status_conectores({})
    assert len(itens) == 24
    on = {i["id"] for i in itens if i["conectado"]}
    assert on == {"clima", "relogio"}  # publicos, sem chave
    assert all(i["rotulo"] == "conectado_app" for i in itens if i["id"] in on)
    assert all(i["rotulo"] == "nao_configurado" for i in itens if i["id"] not in on)


def test_com_chave_rotulo_segue_acao_real():
    env = {
        "SPOTIFY_CLIENT_ID": "x", "SPOTIFY_CLIENT_SECRET": "x", "SPOTIFY_REFRESH_TOKEN": "x",
        "TAVILY_API_KEY": "x", "GITHUB_TOKEN": "x", "SLACK_BOT_TOKEN": "x",
        "GEMINI_API_KEY": "x", "WHATSAPP_TOKEN": "x", "TIKTOK_ACCESS_TOKEN": "x",
        "LINKEDIN_ACCESS_TOKEN": "x", "ZE_DELIVERY_TOKEN": "x",
    }
    st = {i["id"]: i for i in status_conectores(env)}
    assert st["spotify"]["rotulo"] == "conectado_app" and st["spotify"]["acao"] == "app"
    assert st["tavily"]["rotulo"] == "conectado_app"
    assert st["clima"]["rotulo"] == "conectado_app"  # publico, sem chave
    assert st["relogio"]["rotulo"] == "conectado_app"
    assert st["github"]["rotulo"] == "uso_interno"
    assert st["gemini"]["rotulo"] == "uso_interno"
    assert st["slack"]["rotulo"] == "conectado_app" and st["slack"]["acao"] == "app"
    assert st["whatsapp"]["rotulo"] == "sem_acao"
    contagem = {}
    for i in st.values():
        contagem[i["rotulo"]] = contagem.get(i["rotulo"], 0) + 1
    assert contagem == {"conectado_app": 5, "uso_interno": 2, "sem_acao": 4, "nao_configurado": 13}


def test_js_usa_acao_do_servidor_e_nao_promete_acao_inexistente():
    assert "connAcaoEstado[c.id]=c.acao||'nenhuma'" in JS
    assert "function connAcao(nome)" in JS
    assert "Uso interno" in JS and "Sem ação" in JS
    assert "Já está funcionando, sem logar de novo." not in JS
    assert "nome==='Binance'" not in JS or "nomeCurto" in JS
    assert "'Binance demo':['binance_demo']" in JS  # match do nome que o servidor manda
    assert "Só a chave configurada no servidor. Sem ação no app ainda." in JS
    # v32 preservado: OAuth generico e Slack continuam no JS
    assert "var CONN_OAUTH=" in JS and "'/oauth/'+prov+'/inicio'" in JS
    assert "connAcao(n)==='app'" in JS

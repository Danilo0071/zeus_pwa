# Danilo 30/12 21:01: clima falado sem resposta + sem voz de saida.
import pathlib
RAIZ = pathlib.Path(__file__).resolve().parents[1]
SERV = (RAIZ / "agentes/zeus_app_servidor.py").read_text()
JS = (RAIZ / "zeus-app-fix.js").read_text()
LOADER = (RAIZ / "zeus-v35.html").read_text()

def test_clima_direto_no_atalho_da_voz():
    assert "clima direto ms=%d ok=%s" in SERV
    assert '_det_clima["final"] = True' in SERV

def test_wrapper_nao_pula_clima():
    assert "interna = (_deterministico_v108(texto) if any" in SERV

def test_tts_com_token_curto():
    assert '"/conversa", "/telemetria", "/tts",' in SERV
    assert 'chave=("tts" if self.path == "/tts" else' in SERV

def test_voz_aparelho_avanca_e_antonio_reserva():
    assert "antonio_streamlit_primeiro" in JS
    assert "function(){avancar();}" in JS
    assert "aparelhoReserva" in JS

def test_clima_retry_cliente_e_loader_v112():
    assert "conversa_retry_local" in JS
    assert "VERSAO_FIX='115'" in LOADER


def test_erro_nao_conta_como_respondido():
    # bronca de repeticao so apos entrega com sucesso
    assert "normP===ultimaPerguntaRespondida" in JS
    assert "limparRespondidaSe(texto)" in JS
    assert "marcarRespondida(texto)" in JS

def test_pagina_direta_sem_token_sem_ponte_morta():
    assert "erroSemToken:true" in JS
    assert "Math.max(tetoMs||9000,45000)" not in JS
    assert "tetoMs:_local?12000:65000" in JS

def test_clima_prazo_duro_e_log_chegada():
    assert "clima direto chegou" in SERV
    assert "_th_clima.join(6.0)" in SERV
    assert '"acao": "clima_erro"' in SERV
    assert "auth 403 rota=" in SERV


def test_sensacao_termica_e_clima_por_sentido():
    assert "sensacao termica" in JS and "ta calor" in JS
    assert "tempo hoje" in JS
    assert '"sensacao termica"' in SERV and '"ta calor"' in SERV

def test_pergunta_livre_retry_e_poll_longo():
    assert "tetoMs:_local?12000:65000" in JS
    assert "pergunta livre falada: POST nao morre em 9s" in JS

def test_antonio_primeiro_player_dono_unico():
    assert "antonio_streamlit_primeiro" in JS
    bloco = JS.split("antonio_streamlit_primeiro")[1][:5200]
    assert "comVozPlayerInterno" in bloco and "urlAtual=URL.createObjectURL(b)" in bloco
    assert "voz_aparelho_reserva" in JS and "voz_falha_final" in JS
    assert "tts chegou escopo_streamlit" in SERV

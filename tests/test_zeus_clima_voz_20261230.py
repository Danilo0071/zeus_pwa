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
    assert '"/conversa", "/telemetria", "/tts"' in SERV
    assert 'chave="tts" if self.path == "/tts"' in SERV

def test_voz_aparelho_avanca_e_antonio_reserva():
    assert "antonio_reserva_streamlit" in JS
    assert "function(){avancar();}" in JS
    assert "if(!falouAparelho)antonioReserva();" in JS

def test_clima_retry_cliente_e_loader_v112():
    assert "conversa_retry_local" in JS
    assert "VERSAO_FIX='113'" in LOADER


def test_erro_nao_conta_como_respondido():
    # bronca de repeticao so apos entrega com sucesso
    assert "normP===ultimaPerguntaRespondida" in JS
    assert "limparRespondidaSe(texto)" in JS
    assert "marcarRespondida(texto)" in JS

def test_pagina_direta_sem_token_sem_ponte_morta():
    assert "erroSemToken:true" in JS
    assert "Math.max(tetoMs||9000,45000)" not in JS
    assert "tetoMs:12000" in JS

def test_clima_prazo_duro_e_log_chegada():
    assert "clima direto chegou" in SERV
    assert "_th_clima.join(6.0)" in SERV
    assert '"acao": "clima_erro"' in SERV
    assert "auth 403 rota=" in SERV

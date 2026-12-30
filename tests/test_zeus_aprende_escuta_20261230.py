import pathlib
import time

from agentes import zeus_procedimentos as proc

RAIZ = pathlib.Path(__file__).resolve().parents[1]
RESPOSTA = (
    "Roteador reiniciando toda noite costuma ser um de tres problemas. "
    "Fonte de alimentacao fraca ou falhando e a primeira suspeita. "
    "Superaquecimento tambem derruba o aparelho de madrugada. "
    "Firmware com reinicio automatico ou reconexao de madrugada "
    "pode cortar a internet. Rede eletrica com microcorte ou pico "
    "durante a noite reinicia o roteador. Teste a fonte com uma "
    "emprestada de mesma tensao por uma noite. Aponte um ventilador "
    "para o roteador por uma noite. Olhe o log no horario da queda e "
    "desligue o reinicio automatico. Teste com nobreak para descartar "
    "microcorte. A fonte costuma ser a culpada numero um."
)


def _isolar(tmp_path):
    proc._ARQ = str(tmp_path / "procedimentos.json")
    proc._FICHAS = []
    proc._CARREGADO = True
    for chave in proc._METRICAS:
        proc._METRICAS[chave] = 0


def test_conversa_longa_vira_ficha_e_parafrase_responde_rapido(tmp_path):
    _isolar(tmp_path)
    ficha = proc.registrar_conversa(
        "Meu roteador de casa está reiniciando sozinho toda noite e a "
        "internet cai. O que pode ser?",
        RESPOSTA, fonte="conversa", tempo_ms=60000)
    assert ficha and ficha["tipo"] == "conversa_longa"
    assert ficha["estrutura"]["causas"]
    assert ficha["estrutura"]["testes"]
    assert ficha["estrutura"]["conclusao"]
    inicio = time.monotonic()
    r = proc.buscar(
        "minha internet cai toda noite e o roteador liga de novo "
        "sozinho, o que eu confiro primeiro?")
    tempo = time.monotonic() - inicio
    assert r and r["llm"] is False
    assert tempo < 1
    assert r["tempo_ms"] < 1000
    assert "Confira primeiro" in r["resposta"]
    assert "fonte" in r["resposta"].lower()
    assert r["resposta"] != RESPOSTA
    assert r["metricas"]["procedimento_cache"] == 1
    assert r["metricas"]["tempo_procedimento_ultimo_ms"] >= 1


def test_nao_aprende_erro_nem_segredo(tmp_path):
    _isolar(tmp_path)
    assert proc.registrar_conversa(
        "roteador reiniciando", "meu servidor nao respondeu " * 30) is None
    assert proc.registrar_conversa(
        "qual minha senha do roteador", RESPOSTA) is None
    assert proc.buscar("roteador lento durante o dia") is None


def test_escuta_streamlit_e_transcricao_ao_vivo():
    fix = (RAIZ / "zeus-app-fix.js").read_text(encoding="utf-8")
    comp = (RAIZ / "zeus_v35_componente" / "index.html").read_text(
        encoding="utf-8")
    servidor = (RAIZ / "agentes" / "zeus_app_servidor.py").read_text(
        encoding="utf-8")
    assert 'allow="microphone *; autoplay *"' in comp
    assert "frameElement" in comp and "microphone" in comp
    assert "zeusTranscricaoAoVivo" in fix
    assert "barraTranscricao(txt" in fix
    assert "ouvindo você… pode falar" in fix
    assert "if(modoStreamlit())return;" in fix
    assert "srTeveResultado" in fix
    assert "rec.lang='pt-BR'; rec.interimResults=true;" in fix
    assert "_stt_streamlit" in servidor
    assert '"/saude"' in servidor
    assert "registrar_conversa" in servidor

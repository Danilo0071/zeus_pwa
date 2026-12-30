import pathlib
import sys
from datetime import datetime
from zoneinfo import ZoneInfo

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from agentes.zeus_calculadora_relogio import interceptar

AGORA = datetime(2026, 12, 29, 21, 50, tzinfo=ZoneInfo("America/Sao_Paulo"))


def r(q):
    return interceptar(q, agora=AGORA)


def test_contas_basicas_ptbr():
    assert r("quanto é 2+2?").endswith("= 4.")
    assert r("Zeus, quanto é 15% de 200?").endswith("= 30.")
    assert r("200 mais 10%").endswith("= 220.")
    assert r("200 menos 10%").endswith("= 180.")
    assert r("1.234,56 + 0,44").endswith("= 1.235.")
    assert r("(3+4) x 5").endswith("= 35.")
    assert r("quanto é dois mais dois").endswith("= 4.")
    assert r("calcule 10 dividido por 4").endswith("= 2,5.")
    assert r("17 mod 5").endswith("= 2.")


def test_cientifica():
    assert r("raiz quadrada de 144").endswith("= 12.")
    assert r("seno de 30 graus").endswith("= 0,5.")
    assert r("cosseno de 60 graus").endswith("= 0,5.")
    assert r("2 elevado a 10").endswith("= 1.024.")
    assert r("5 ao quadrado").endswith("= 25.")
    assert r("fatorial de 5").endswith("= 120.")
    assert r("log de 1000").endswith("= 3.")
    assert r("ln de e").endswith("= 1.")
    assert r("2 pi").endswith("= 6,2831853072.")


def test_relogio_data():
    assert r("que horas são?") == "Agora são 21:50 (Brasília)."
    assert r("que dia é hoje?") == "Hoje é terça-feira, 29 de dezembro de 2026."
    assert r("qual a data de hoje?") == "Hoje é terça-feira, 29 de dezembro de 2026."
    assert r("amanhã é que dia?") == "Amanhã é quarta-feira, 30 de dezembro de 2026."
    assert r("ontem foi que dia?") == "Ontem foi segunda-feira, 28 de dezembro de 2026."
    assert r("que dia vai ser daqui a 10 dias?") == \
        "Daqui a 10 dias vai ser sexta-feira, 8 de janeiro de 2027."
    assert r("quantos dias faltam para 31 de dezembro?").startswith("Faltam 2 dias")


def test_nao_intercepta():
    # preco/busca/conversa seguem o fluxo normal (LLM/busca)
    assert r("quanto é o preço do bitcoin?") is None
    assert r("que horas são o jogo?") is None
    assert r("oi, tudo bem?") is None
    assert r("busca preço da gasolina") is None
    assert r("42") is None


def test_erros_deterministicos():
    assert "divisão por zero" in r("10 dividido por 0")
    assert "negativo" in r("sqrt(-1)")
    assert "grande demais" in r("fatorial de 999")


def test_app_liga_antes_do_codespace_e_llm():
    app = (pathlib.Path(__file__).resolve().parents[1] / "app.py").read_text(
        encoding="utf-8", errors="ignore")
    i_calc = app.index("zeus_calculadora_relogio import interceptar")
    # dentro do processar_prompt do chat: calculadora antes do
    # Codespace e da hora antiga (que segue como reserva)
    assert i_calc < app.index("zeus_codespace import interceptar", i_calc)
    assert i_calc < app.index("_hora_det = _zeus_hora_resposta", i_calc)

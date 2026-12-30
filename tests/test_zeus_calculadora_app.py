import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from agentes.zeus_calculadora_relogio import interceptar


def test_conta_e_relogio_no_app():
    assert interceptar("quanto é 15% de 200?").endswith("= 30.")
    assert interceptar("raiz quadrada de 144").endswith("= 12.")
    assert interceptar("que horas são?").startswith("Agora são ")
    assert interceptar("quanto é o preço do bitcoin?") is None


def test_servidor_liga_calculadora_antes_de_codespace_e_llm():
    srv = (pathlib.Path(__file__).resolve().parents[1]
           / "agentes" / "zeus_app_servidor.py").read_text(
               encoding="utf-8", errors="ignore")
    assert "zeus_calculadora_relogio import interceptar" in srv
    # /conversa (app iPhone): calculadora antes do agente navegador
    assert srv.index("_calc = _calculadora_acao(t)") < srv.index(
        "interceptar_app as _zc_app")
    # conversar(): calculadora antes do classificador github/LLM
    i_conv = srv.index("def conversar(texto):")
    assert srv.index("_calculadora_acao(t)", i_conv) < srv.index(
        "_gh = github_acao(t)", i_conv)

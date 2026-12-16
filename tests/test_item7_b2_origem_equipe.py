"""Ligação da equipe a leituras B2 puras, sem executar o bot ou rede."""
import ast
from pathlib import Path
from types import SimpleNamespace


def _extrair(nome, ambiente):
    fonte = Path(__file__).resolve().parents[1] / "bot_telegram_loop.py"
    arvore = ast.parse(fonte.read_text(encoding="utf-8"))
    funcoes = [n for n in ast.walk(arvore)
               if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
               and n.name == nome]
    assert len(funcoes) == 1
    modulo = ast.fix_missing_locations(ast.Module(body=[funcoes[0]], type_ignores=[]))
    exec(compile(modulo, str(fonte), "exec"), ambiente)
    return ambiente[nome]


def test_equipe_passando_leitor_puro_no_registro_e_contexto():
    chamadas = []
    puro = lambda chave: {"origem": "b2"}

    def leitura_mista(*args):
        raise AssertionError("leitor R2-first não pode fingir ser B2")

    def registrar(leitor, salvar, *args, **kwargs):
        chamadas.append(("registro", leitor))
        return {"ok": False}

    def contexto(leitor, salvar, *args, **kwargs):
        chamadas.append(("contexto", leitor))
        return ["lição"]

    ambiente = {"_NEURALESE_MEM_MOD": SimpleNamespace(
                    registrar_licao_equipe=registrar, contexto_licoes=contexto),
                "b2_baixar": leitura_mista, "b2_baixar_puro": puro,
                "b2_salvar": lambda *a: None, "b2_listar": lambda *a: []}
    assert _extrair("_reg_licao", ambiente)("e", "c", "r", "p") == {"ok": False}
    assert _extrair("_ler_licoes", ambiente)("tema") == "lição"
    assert chamadas == [("registro", puro), ("contexto", puro)]


def test_b2_puro_nao_usa_cache_nem_cura_r2():
    fonte = Path(__file__).resolve().parents[1] / "bot_telegram_loop.py"
    arvore = ast.parse(fonte.read_text(encoding="utf-8"))
    puro = next(n for n in arvore.body if isinstance(n, ast.FunctionDef)
                and n.name == "b2_baixar_puro")
    chamadas = [n for n in ast.walk(puro) if isinstance(n, ast.Call)
                and isinstance(n.func, ast.Name) and n.func.id == "_b2_tentar_b2"]
    assert len(chamadas) == 1
    keywords = {k.arg: ast.literal_eval(k.value) for k in chamadas[0].keywords}
    assert keywords == {"usar_cache": False, "r2_ausente": False}

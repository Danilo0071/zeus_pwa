"""Danilo 23/12 18:22: ontem 22/12 exato, unica diferenca cerca US$4."""
import ast, pathlib, sys
ROOT = pathlib.Path(__file__).resolve().parents[1]
BOT = (ROOT / "bot_telegram_loop.py").read_text()
sys.path.insert(0, str(ROOT / "agentes"))

def _fn(nome):
    tree = ast.parse(BOT)
    node = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == nome)
    ns = {}; exec(compile(ast.Module([node], []), "bot", "exec"), ns); return ns[nome]

def test_cerca_max_4_dolares():
    f = _fn("_stop_cercar_prejuizo")
    assert f(-3.19, -14.0, 14.0) == -14.0
    assert f(-3.20, -14.0, 14.0) == -4.00
    assert f(-10.0, -14.0, 14.0) == -4.00
    assert f(-10.0, 0.5, 14.0) == 0.5

def test_margem_ontem_sem_teto_5():
    assert 'min(float(plano["margem_max_pct"] or 5.0), 5.0)' not in BOT
    assert 'plano.get("balcao") == "grande" else plano["margem_max_pct"]' in BOT

def test_segunda_etapa_mantida():
    exe = (ROOT / "agentes/zeus_plano_exec.py").read_text()
    val = (ROOT / "agentes/zeus_plano_validacao.py").read_text()
    assert "segunda etapa religada igual ontem" in exe
    assert "_plano_ts(plano) is None" in val

def test_escada_546_intacta():
    assert "recuo = 0.45 if faixa < 1.5 else 0.38 if faixa < 2.0 else 0.32" in BOT

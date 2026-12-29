"""Danilo 23/12 18:22: ontem exato + cerca stop max US$4."""
import ast, pathlib
ROOT = pathlib.Path(__file__).resolve().parents[1]
BOT = (ROOT / "bot_telegram_loop.py").read_text()
def _fn(nome):
    tree = ast.parse(BOT)
    node = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == nome)
    ns = {}; exec(compile(ast.Module([node], []), "bot", "exec"), ns); return ns[nome]
def test_cerca_na_vigilia():
    assert "stop_novo = _stop_cercar_prejuizo(pnl, stop_novo, r_usdt)" in BOT
def test_cerca_max_4():
    f = _fn("_stop_cercar_prejuizo")
    assert f(-3.19, -14.0, 14.0) == -14.0
    assert f(-3.20, -14.0, 14.0) == -4.00
    assert f(-10.0, 0.5, 14.0) == 0.5
def test_escada_lucro_intacta():
    assert "recuo = 0.45 if faixa < 1.5 else 0.38 if faixa < 2.0 else 0.32" in BOT
    assert "be_gatilho = 0.60 * _r_be" in BOT
def test_fechar_manual_ponte():
    assert '== "FECHAR"' in BOT and "FECHAR_MANUAL_PONTE" in BOT

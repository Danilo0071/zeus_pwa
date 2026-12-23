"""Danilo 23/12 08:34: comum margem5; grande so A+ balcao+catalisador."""
import ast
import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[1]
BOT = (ROOT / "bot_telegram_loop.py").read_text()


def _fn(nome):
    tree = ast.parse(BOT)
    node = next(n for n in tree.body
                if isinstance(n, ast.FunctionDef) and n.name == nome)
    ns = {}
    exec(compile(ast.Module([node], []), "bot", "exec"), ns)
    return ns[nome]


def test_grande_exige_balcao_e_catalisador():
    assert 'plano.get("balcao") == "grande"' in BOT
    assert 'plano.get("catalisador") is True' in BOT
    # vaga comum: teto margem_pct 5, margem 20 sem catalisador nao dispara
    assert 'min(float(plano["margem_max_pct"] or 5.0), 5.0)' in BOT


def test_cerca_grande_r_cheio():
    f = _fn("_stop_cercar_prejuizo")
    r = 14.1  # grande A+ margem20
    assert f(-0.79 * r, -r, r) == -r
    assert abs(f(-0.80 * r, -r, r) - (-0.95 * r)) < 1e-9  # ~-13,40
    r = 3.53  # comum margem5
    assert abs(f(-0.80 * r, -r, r) - (-0.95 * r)) < 1e-9  # ~-3,35


def test_escada_lucro_intacta():
    assert "recuo = 0.45 if faixa < 1.5 else 0.38 if faixa < 2.0 else 0.32" in BOT

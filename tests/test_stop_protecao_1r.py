import ast
from pathlib import Path

def _carregar():
    candidatos = [Path(__file__).resolve().parent.parent / "bot_telegram_loop.py",
                  Path("bot_telegram_loop.py")]
    src = next(p for p in candidatos if p.exists()).read_text(encoding="utf-8")
    tree = ast.parse(src)
    fn = [n for n in tree.body
          if isinstance(n, ast.FunctionDef) and n.name == "_stop_protecao_1r"][0]
    ns = {}
    exec(compile(ast.Module([fn], []), "bot_telegram_loop.py", "exec"), ns)
    return ns["_stop_protecao_1r"]

f = _carregar()
R = 6.0  # R real forte: cerca US$6

# Regra 2R (Danilo 28/12 19:21): sem trava de lucro abaixo de +1R,
# BE so apos +1R, trailing arma +1,5R distancia 0,5R trava min +1R.
def test_abaixo_1r_sem_trava_lucro():
    assert f(0.60 * R, -R, R) == -R
    assert f(0.60 * R, 0.15 * R, R) == 0.0  # degrau miudo cortado

def test_be_so_apos_1r():
    assert f(1.00 * R, -R, R) == 0.0
    assert f(1.49 * R, 0.25 * R, R) == 0.0

def test_trailing_15r_trava_1r():
    assert f(1.50 * R, 0.0, R) == 1.00 * R

def test_pico_25r_trava_2r():
    assert f(2.50 * R, 1.00 * R, R) == 2.00 * R

def test_stop_nunca_recua_acima_1r():
    assert f(2.00 * R, 1.80 * R, R) == 1.80 * R

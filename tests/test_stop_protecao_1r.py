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
R = 14.041302

def test_pico_xmr_sobe_stop_para_8_29():
    assert abs(f(15.314716583, 3.5103255, R) - 8.294065583) < 1e-6

def test_abaixo_de_1r_mantem_breakeven():
    assert f(13.0, 3.5103255, R) == 3.5103255

def test_1_5r_stop_em_1r():
    assert abs(f(21.061953, 8.294065583, R) - 14.041302) < 1e-6

def test_stop_nunca_recua():
    assert f(16.0, 14.041302, R) == 14.041302

import ast
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "bot_telegram_loop.py"

def _cerca():
    tree = ast.parse(SRC.read_text())
    fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef)
              and n.name == "_stop_cercar_prejuizo")
    ns = {}
    exec(compile(ast.Module([fn], []), str(SRC), "exec"), ns)
    return ns["_stop_cercar_prejuizo"]

def test_manual_grande_r14_cerca_menos7_menos91_nao_menos2():
    c = _cerca()
    # CRV/ENA 16/12: R~14, ruido -2,00 cortava em 2-4min. Manual segura.
    assert c(-2.0, -14.0, 14.0, manual=True) == -14.0
    assert c(-6.9, -14.0, 14.0, manual=True) == -14.0
    assert c(-7.0, -14.0, 14.0, manual=True) == -9.1
    assert c(-10.0, -14.0, 14.0, manual=True) == -9.1

def test_auto_mantem_cerca_cedo_teto_r4():
    c = _cerca()
    assert c(-1.39, -14.0, 14.0) == -14.0
    assert c(-1.4, -14.0, 14.0) == -2.0
    assert abs(c(-1.29, -3.66, 3.66) - (-1.83)) < 1e-9

def test_manual_normal_e_lucro_intactos():
    c = _cerca()
    assert c(-1.8, -3.66, 3.66, manual=True) == -3.66
    assert abs(c(-1.83, -3.66, 3.66, manual=True) - (-0.65 * 3.66)) < 1e-9
    assert c(-5.0, 0.5, 14.0, manual=True) == 0.5  # BE/lucro intacto
    assert c(-5.0, -14.0, None, manual=True) == -14.0

def test_flag_manual_ligada_entrada_e_vigia():
    s = SRC.read_text()
    assert '"plano_manual": _manual' in s
    assert 'entrada_plano_manual' in s
    assert s.count('manual=_manual_pos') == 2

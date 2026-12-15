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

# Nova calibracao (15/12, pacote agentes letais): arma em 0,75R e o
# recuo aperta com o lucro -- 0,75-1,5R -> 0,40R; 1,5-2R -> 0,30R;
# >=2R -> 0,25R (antes: so >=1R com recuo fixo de 0,50R).

def test_pico_xmr_sobe_stop_para_9_70():
    # 1,09R: recuo 0,40R (antes 0,50R dava 8,29)
    assert abs(f(15.314716583, 3.5103255, R) - 9.698195783) < 1e-6

def test_abaixo_de_1r_mas_acima_de_0_75r_ja_arma():
    # 0,93R ja protege: candidato = pnl - 0,40R, acima do breakeven
    assert abs(f(13.0, 3.5103255, R) - 7.3834792) < 1e-6

def test_abaixo_de_0_75r_mantem_stop():
    assert f(0.74 * R, 3.5103255, R) == 3.5103255

def test_1_5r_stop_com_recuo_0_30r():
    # 1,5R: recuo cai para 0,30R (antes 0,50R dava stop em 1R)
    assert abs(f(21.061953, 9.698195783, R) - 16.8495624) < 1e-6

def test_stop_nunca_recua():
    assert f(16.0, 14.041302, R) == 14.041302

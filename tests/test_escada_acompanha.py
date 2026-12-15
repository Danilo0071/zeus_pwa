import ast, pathlib
src=(pathlib.Path(__file__).resolve().parents[1]/"bot_telegram_loop.py").read_text()
tree=ast.parse(src)
fn=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=="_stop_protecao_1r"][0]
ns={}; exec(compile(ast.Module([fn],[]),"<fn>","exec"),ns)
f=ns["_stop_protecao_1r"]; R=14.0413
def test_pico_xmr():
    assert abs(f(15.3147,3.5103,R)-8.2941)<1e-3
def test_sobe_com_lucro():
    assert abs(f(21.06,8.2941,R)-14.0394)<1e-3
def test_ruido_nao_move():
    # alta pequena <0,05R nao reescreve stop (sem ruido)
    assert f(15.60,8.2941,R)==8.2941
def test_apos_parcial_acompanha_metade():
    # metade restante: pnl 10,5 = 1,5R_eff (R_eff=7,02), stop=pnl-0,5R_eff
    assert abs(f(10.53,7.0207,R,0.5)-7.0197)<0.01 or f(10.53,7.0207,R,0.5)>=7.0207
    assert abs(f(12.0,7.0207,R,0.5)-8.4897)<1e-3
def test_nunca_recua():
    assert f(14.5,14.0394,R)==14.0394
def test_parcial_por_nivel_no_codigo():
    assert "pnl >= 1.10 * r_usdt" in src
    assert "ult_novo >= 1 and ult == 0" not in src

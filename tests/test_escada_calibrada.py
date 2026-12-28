import ast, pathlib
src=(pathlib.Path(__file__).resolve().parents[1]/"bot_telegram_loop.py").read_text()
tree=ast.parse(src); ns={}
for nome in ("_stop_protecao_1r",):
    fn=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name==nome][0]
    exec(compile(ast.Module([fn],[]),"<fn>","exec"),ns)
f=ns["_stop_protecao_1r"]; R=14.0413
def test_xmr_pico_cercado():
    # sequencia XMR: pico 23,75 cercado >=19,5 (antes 16,7); devolve <=0,30R
    stop=0.0
    for pnl in (14.04,18.0,21.31,23.75):
        stop=max(stop,f(pnl,stop,R,1.0))
    assert abs(stop-(23.75-0.5*R))<1e-6  # trailing 0,5R
def test_arma_antes_1r_bard():
    # Regra 2R: nada de trava abaixo 1R; BE em 1R; lucro so 1,5R
    assert f(0.99*R,0.0,R)==0.0
    assert f(1.0*R,0.0,R)==0.0
    assert f(1.49*R,0.0,R)==0.0
def test_recuo_progressivo():
    assert abs(f(1.5*R,0.0,R)-1.0*R)<1e-6
    assert abs((2*R-f(2*R,0.0,R))-0.5*R)<1e-6
def test_be_mais_cedo_no_codigo():
    assert "be_gatilho = 1.00 * _r_be" in src
    assert "be_stop = 0.0 if _r_be" in src
def test_entrada_correcao_score_forte():
    # 15m contra nao barra score forte com 1h alinhada; 1h contra barra
    assert 'sinal.get("tend_1h") != dirn' in src
    assert "abs(int(sinal.get(\"score\", 0))) < SCORE_FORTE" in src
    assert "tendência 15m/1h não alinhada" not in src

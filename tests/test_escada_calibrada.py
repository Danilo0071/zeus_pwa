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
    assert stop>=19.5 and 23.75-stop<=0.30*R+1e-6
def test_arma_antes_1r_bard():
    # BARD: protecao arma em 0,75R (antes so 1R, pico virava stop cheio)
    assert f(0.75*R,0.0,R)>0.3*R
    assert f(0.74*R,0.0,R)==0.0
def test_recuo_progressivo():
    assert abs((R-f(R,0.0,R))-0.40*R)<1e-6
    assert abs((2*R-f(2*R,0.0,R))-0.25*R)<1e-6
def test_be_mais_cedo_no_codigo():
    assert "be_gatilho = 0.40 * r_usdt" in src
    assert "be_stop = 0.20 * r_usdt" in src
def test_entrada_correcao_score_forte():
    # 15m contra nao barra score forte com 1h alinhada; 1h contra barra
    assert 'sinal.get("tend_1h") != dirn' in src
    assert "abs(int(sinal.get(\"score\", 0))) < SCORE_FORTE" in src
    assert "tendência 15m/1h não alinhada" not in src

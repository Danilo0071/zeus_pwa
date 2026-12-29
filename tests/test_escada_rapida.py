import ast, math, pathlib
src=(pathlib.Path(__file__).resolve().parents[1]/"bot_telegram_loop.py").read_text()
tree=ast.parse(src); ns={"math":math,"QUICK_TP_CAP_USDT":0,"BE_STOP_USDT":0.5,"BE_GATILHO_USDT":1}
for n in tree.body:
    if isinstance(n,ast.FunctionDef) and n.name in ("avaliar_degraus","_stop_protecao_1r","decidir_saida_degraus"):
        exec(compile(ast.Module(body=[n],type_ignores=[]),"<f>","exec"),ns)
def test_simulacao_xmr_trava_antes_sumir():
    R=14.04; stop=3.51; ult=0
    # sobe: parcial ja em 1R, stop acompanha pico-0,5R
    for pnl in (14.04,18.0,23.75):
        stop,ult=ns["avaliar_degraus"](pnl,stop,ult,R,0.1*R)
        stop=max(stop,ns["_stop_protecao_1r"](pnl,stop,R,1.0))
    assert stop>=16.7
    # recua ate stop: sai STEP na hora
    assert ns["decidir_saida_degraus"](stop-0.01,stop,R)=="STEP_TRAILING_TP"
def test_sem_espera_maker_nem_analista():
    assert 'motivo.startswith("QUICK_TP")' in src
    assert 'codigo in ("STEP_TRAILING_TP", "BREAKEVEN_STOP", "PINGA_TP", "CORTE_CONFIRMADO")' in src  # saida dinamica 29/12 tambem sem analista
    assert "pnl_liquido >= 1.50 * r_usdt" in src and "_parcial_devida(pnl, stop_novo" in src
def test_parcial_mercado_imediato():
    trecho=src.split("def _fechar_parcial_50")[1].split("def vigiar")[0]
    assert "enviar_ordem(lado_fecha, qtd_parcial" in trecho
    assert "enviar_ordem_limit" not in trecho
def test_escada_larga_2212_lucro_corre():
    R=4.0
    # saida dinamica 29/12: trailing arma 0,75R recuo 0,45R: pico 0,60R nao arma (-R); 0,75R trava 0,30R; 1,50R trava 1,05R; 2R trava 1,55R
    assert abs(ns["_stop_protecao_1r"](0.60*R,-R,R,1.0)-(-R))<1e-9
    assert abs(ns["_stop_protecao_1r"](0.75*R,-R,R,1.0)-0.30*R)<1e-9
    assert abs(ns["_stop_protecao_1r"](1.50*R,-R,R,1.0)-1.05*R)<1e-9
    assert abs(ns["_stop_protecao_1r"](2.00*R,-R,R,1.0)-1.55*R)<1e-9
    assert "be_gatilho = 0.60 * _r_be" in src and "be_stop = 0.25 * _r_be" in src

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
    assert 'codigo not in ("STEP_TRAILING_TP", "BREAKEVEN_STOP", "PINGA_TP")' in src  # Danilo 21/12 pinga tambem sem analista
    assert "pnl_liquido >= 1.50 * r_usdt" in src and "_parcial_devida(pnl, stop_novo" in src
def test_parcial_mercado_imediato():
    trecho=src.split("def _fechar_parcial_50")[1].split("def vigiar")[0]
    assert "enviar_ordem(lado_fecha, qtd_parcial" in trecho
    assert "enviar_ordem_limit" not in trecho

def test_regra_2r_lucro_maior_que_perda():
    R=4.0
    # regra 2R 28/12: <1R sem trava; BE +1R; trailing +1,5R dist 0,5R
    assert ns["_stop_protecao_1r"](0.60*R,-R,R,1.0)==-R
    assert ns["_stop_protecao_1r"](1.00*R,-R,R,1.0)==0.0
    assert abs(ns["_stop_protecao_1r"](1.50*R,0.0,R,1.0)-1.00*R)<1e-9
    assert abs(ns["_stop_protecao_1r"](2.50*R,1.00*R,R,1.0)-2.00*R)<1e-9
    assert "be_gatilho = 1.00 * _r_be" in src and "be_stop = 0.0 if _r_be" in src

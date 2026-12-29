import ast, pathlib
src=(pathlib.Path(__file__).resolve().parents[1]/"bot_telegram_loop.py").read_text()
tree=ast.parse(src)
ns={}
for nome in ("_stop_protecao_1r","_parcial_devida"):
    fn=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name==nome][0]
    exec(compile(ast.Module([fn],[]),"<fn>","exec"),ns)
f=ns["_stop_protecao_1r"]; parcial=ns["_parcial_devida"]; R=14.0413
def test_pico_xmr():
    assert abs(f(15.3147,3.5103,R)-9.6982)<1e-3  # 1,09R recuo 0,40R
def test_sobe_com_lucro():
    assert abs(f(21.31,9.6982,R)-17.0976)<1e-3  # 1,50R recuo 0,30R
def test_ruido_nao_move():
    # alta pequena nao reescreve stop (histerese 0,03R)
    assert f(15.40,9.6982,R)==9.6982  # candidato < stop+0,03R
def test_apos_parcial_acompanha_metade():
    # metade restante: pnl 10,5 = 1,5R_eff (R_eff=7,02), stop=pnl-0,5R_eff
    assert abs(f(10.53,7.0207,R,0.5)-7.0197)<0.01 or f(10.53,7.0207,R,0.5)>=7.0207
    assert abs(f(12.0,7.0207,R,0.5)-9.8938)<1e-3  # 1,71R_eff recuo 0,30R_eff
def test_nunca_recua():
    assert f(14.5,17.0976,R)==17.0976
def test_parcial_por_nivel_no_codigo():
    # Escada combinada: parcial 50% ja em 1,00R (nao 1,10R), por nivel
    # via _parcial_devida, nao por transicao de degrau.
    assert "pnl_liquido >= 1.00 * r_usdt" in src
    assert "_parcial_devida(pnl, stop_novo" in src
    assert "pnl >= 1.10 * r_usdt" not in src
    assert "ult_novo >= 1 and ult == 0" not in src
def test_parcial_fronteira_1r():
    # Exatamente 1,00R com pnl acima do stop: parcial devida.
    assert parcial(R, R*0.5, R, False) is True
    # Abaixo de 1,00R: ainda nao.
    assert parcial(R-0.01, R*0.5, R, False) is False
    # Ja feita: nao repete.
    assert parcial(R, R*0.5, R, True) is False
    # Saida ja devida (pnl <= stop): fecha tudo primeiro, sem parcial.
    assert parcial(R, R, R, False) is False
    assert parcial(R, R+1.0, R, False) is False
    # Sem R conhecido: nao dispara.
    assert parcial(R, 0.0, None, False) is False
    assert parcial(R, 0.0, 0, False) is False

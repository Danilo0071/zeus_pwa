from agentes.zeus_plano_exec import avaliar_plano

PLANO={"par":"BTCUSDT","lado":"BUY","zona_min":99.0,"zona_max":101.0,"stop_pct":1.2,"tp_pct":4.5,"margem_pct":5,"vol_min":0.85}

def _av(**kw):
    base=dict(score=4,var_24h_pct=1.0,rsi=50.0,ema200_dist_pct=0.0,stops_hoje=0,abertas_lados=[])
    base.update(kw)
    return avaliar_plano(dict(PLANO),100.0,1.0,0.0,0.10,**base)

def test_plano_limpo_passa():
    ok,motivo,_=_av()
    assert ok,motivo

def test_localizacao_barra():
    ok,motivo,_=_av(var_24h_pct=6.0,rsi=70.0)
    assert not ok and "localiza" in motivo

def test_anti_churn_barra():
    ok,motivo,_=_av(stops_hoje=2)
    assert not ok and "anti-churn" in motivo

def test_segunda_direcao_barra():
    ok,motivo,_=_av(score=2,abertas_lados=["BUY"])
    assert not ok and "segunda" in motivo

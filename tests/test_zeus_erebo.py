from agentes.zeus_nao_execucao import fantasma_erebo,classificar_fantasma,pnl_fechado_rotulado,heartbeat_erebo,ajuste_prioridade_erebo,rollback_se_piorar

def test_fantasma_alvo():
    f=fantasma_erebo("BTCUSDT","BUY","veto",preco=100.0,score=4,vol=1.0,rrliq=2.0,stop_pct=1.2,tp_pct=4.5,agora=1)
    assert f["par"]=="BTCUSDT" and f["muda_parametro"] is False
    assert classificar_fantasma(f,105.0)["resultado"]=="alvo_batido"

def test_prioridade_sem_furar_gate():
    a=ajuste_prioridade_erebo(0.8,3,True)
    assert a["depois"]==0.75 and a["muda_parametro_duro"] is False
    assert ajuste_prioridade_erebo(0.8,3,False)["depois"]==0.8
    assert rollback_se_piorar(a,True)==0.8

def test_pnl_e_heartbeat():
    assert pnl_fechado_rotulado("BTCUSDT","BUY",1.5,True)["rotulo"]=="fechado"
    assert pnl_fechado_rotulado("BTCUSDT","BUY",1.5,False)["pnl_liquido"] is None
    assert heartbeat_erebo(agora=1)["muda_parametro"] is False

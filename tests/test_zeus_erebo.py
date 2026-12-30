from agentes.zeus_nao_execucao import classificar_fantasma, fantasma_erebo, heartbeat_erebo, licao_erebo, pnl_fechado_rotulado

def test_fantasma_campos_e_alvo():
    f=fantasma_erebo('PT-1','DIAUSDT','SELL','anti_spam',preco=100,zona_min=99,zona_max=101,score=-4,volume=2.0,rr_liq=2.5,stop_pct=1.2,tp_pct=4.5,ts=1)
    assert f['agente']=='Erebo' and f['score']==-4 and f['rr_liq']==2.5
    c=classificar_fantasma(f,95,margem_usdt=100)
    assert c['resultado']=='alvo_batido' and c['pnl_hipotetico_rotulado']['rotulo']=='pnl_hipotetico_fantasma'

def test_pnl_heartbeat_licao_sem_parametro():
    assert pnl_fechado_rotulado('BTCUSDT','BUY',1,2,-3,'stop')['parcial'] is False
    assert heartbeat_erebo(ts=2)['muda_parametro'] is False
    assert licao_erebo('churn',3)['requer_sim_danilo'] is True

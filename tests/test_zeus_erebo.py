from agentes.zeus_nao_execucao import ajuste_prioridade_erebo, agrupar_erros_erebo, classificar_fantasma, fantasma_erebo, heartbeat_erebo, licao_erebo, pnl_fechado_rotulado, rollback_se_piorar

def test_fantasma_campos_e_alvo():
    f=fantasma_erebo('PT-1','DIAUSDT','SELL','anti_spam',preco=100,zona_min=99,zona_max=101,score=-4,volume=2.0,rr_liq=2.5,stop_pct=1.2,tp_pct=4.5,ts=1)
    assert f['agente']=='Erebo' and f['score']==-4
    assert classificar_fantasma(f,95,margem_usdt=100)['resultado']=='alvo_batido'

def test_licao_repetida_altera_prioridade_sem_furar_gate():
    grupos=agrupar_erros_erebo([{'padrao':'churn','pnl_liquido_usdt':-1}]*3)
    assert grupos['churn']['amostra']==3 and grupos['churn']['perdas']==3
    ajuste=ajuste_prioridade_erebo(0.8,licao_erebo('churn',3),gates_ok=True)
    assert ajuste['depois']==0.75 and ajuste['muda_parametro_duro'] is False
    assert ajuste_prioridade_erebo(0.8,licao_erebo('churn',3),gates_ok=False)['aplicado'] is False
    assert rollback_se_piorar(ajuste,0,-1)['prioridade']==0.8

def test_pnl_heartbeat():
    assert pnl_fechado_rotulado('BTCUSDT','BUY',1,2,-3,'stop')['parcial'] is False
    assert heartbeat_erebo(ts=2)['muda_parametro'] is False

import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "agentes"))
import zeus_plano_exec as pe
import zeus_vigia as vigia
def test_vol_baixo_veto_mesmo_com_catalisador():
    plano={"par":"LINKUSDT","lado":"BUY","zona_min":7.8,"zona_max":7.9,"stop_pct":1.5,"tp_pct":4.5,"vol_min":0.85,"catalisador":True,"origem":"manual"}
    ok, motivo, _ = pe.avaliar_plano(plano,7.85,0.69,0.01,0.10,score=2,catalisador=True)
    assert not ok and "veto" in motivo
    ok, _, rr = pe.avaliar_plano(plano,7.85,1.2,0.01,0.10,score=2)
    assert ok and rr >= 1.8
    assert pe.fator_tamanho_volume(0.5,0.85,True) == 1.0
def test_auto_arme_desligado_no_vigia():
    src=open(os.path.join(os.path.dirname(__file__),"..","agentes","zeus_vigia.py")).read()
    assert "auto_desligado_rollback_1512" in src
    assert "_pe.reconciliar_planos(" not in src

"""Danilo 18/12: vol<0,85 vira tamanho (metade c/ catalisador), nao veto."""
import sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).parents[1] / "agentes"))
import zeus_plano_exec as pe

PLANO = {"par":"ENAUSDT","lado":"BUY","zona_min":0.098,"zona_max":0.102,
         "stop_pct":1.5,"tp_pct":3.3,"margem_max_pct":25,"vol_min":0.85,
         "origem":"manual","catalisador":False}

def test_vol_baixo_com_catalisador_entra_metade():
    ok, mot, rr = pe.avaliar_plano(PLANO, 0.100, 0.4, -0.0003, 0.10,
                                   score=2, catalisador=True)
    assert ok, mot
    assert pe.fator_tamanho_volume(0.4, 0.85, True) == 0.5
    assert PLANO["margem_max_pct"] * 0.5 == 12.5

def test_vol_baixo_sem_catalisador_barrado():
    ok, mot, _ = pe.avaliar_plano(PLANO, 0.100, 0.4, -0.0003, 0.10, score=2)
    assert not ok and "volume" in mot

def test_vol_ok_margem_normal():
    ok, mot, _ = pe.avaliar_plano(PLANO, 0.100, 1.0, -0.0003, 0.10, score=2)
    assert ok, mot
    assert pe.fator_tamanho_volume(1.0, 0.85, False) == 1.0

def test_rr_baixo_barrado_mesmo_vol_alto():
    plano = dict(PLANO, tp_pct=2.0)  # RRliq ~1,19 < 1,8
    ok, mot, _ = pe.avaliar_plano(plano, 0.100, 1.5, -0.0003, 0.10,
                                  score=2, catalisador=True)
    assert not ok and "RR" in mot

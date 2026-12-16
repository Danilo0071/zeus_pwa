import sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "agentes"))
from zeus_plano_exec import avaliar_plano, carregar_planos_exec

INJ = {"par":"INJUSDT","lado":"BUY","zona_min":4.62,"zona_max":4.70,
       "stop_pct":1.5,"tp_pct":3.6,"margem_max_pct":20,"vol_min":0.85}

def test_inj_score_menos4_sem_catalisador_veta():
    ok, motivo, _ = avaliar_plano(INJ, 4.649, 2.35, -0.0114, 0.1, score=-4)
    assert not ok and "score fresco -4 contra BUY" in motivo

def test_score_contra_fraco_nao_barra():
    ok, _, _ = avaliar_plano(INJ, 4.649, 2.35, -0.0114, 0.1, score=-2)
    assert ok

def test_catalisador_libera_contra_forte():
    ok, _, _ = avaliar_plano(INJ, 4.649, 2.35, -0.0114, 0.1, score=-4, catalisador=True)
    assert ok
    plano = dict(INJ, catalisador=True)
    ok, _, _ = avaliar_plano(plano, 4.649, 2.35, -0.0114, 0.1, score=-4)
    assert ok

def test_sem_score_fresco_fail_closed():
    ok, motivo, _ = avaliar_plano(INJ, 4.649, 2.35, -0.0114, 0.1)
    assert not ok and "sem score fresco" in motivo

def test_sell_score_mais3_veta():
    plano = dict(INJ, lado="SELL")
    ok, motivo, _ = avaliar_plano(plano, 4.649, 2.35, 0.0114, 0.1, score=3)
    assert not ok and "contra SELL" in motivo

def test_carregar_preserva_catalisador():
    planos = carregar_planos_exec([dict(INJ, catalisador=True)])
    assert planos and planos[0]["catalisador"] is True
    planos = carregar_planos_exec([dict(INJ, catalisador="sim")])
    assert planos and planos[0]["catalisador"] is False

import json, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "agentes"))
from zeus_plano_exec import (carregar_planos_exec, avaliar_plano,
    risco_maximo_real_usd, validar_regra_2r, stop_regra_2r)

def plano(**kw):
    base={"par":"AVAXUSDT","lado":"BUY","zona_min":5.58,"zona_max":5.61,
          "stop_pct":1.2,"tp_pct":3.8,"margem_pct":10,"vol_min":1.2,
          "balcao":"forte","catalisador":True,"origem":"manual_muse",
          "validado_muse":True,"expira_em":"2999-01-01T00:00:00+00:00"}
    base.update(kw); return base

def carrega(**kw):
    return carregar_planos_exec(json.dumps({"planos":[plano(**kw)]}))

def test_r_real_menor_cerca_teto_stop():
    # forte: notional 1890, stop tecnico 24,6, teto 7,56, cerca 6
    assert risco_maximo_real_usd(1890,1.2,0.10)==6.00
    # comum: notional 945, teto 3,78 manda
    assert abs(risco_maximo_real_usd(945,1.2,0.10)-3.78)<1e-9

def test_alvo_25r_travavel_2r_com_saldo():
    p=carrega()[0]
    ok,m,info=validar_regra_2r(p,0.10,saldo_usdt=4725.91)
    assert ok and info["r_usd"]==6.00 and info["alvo_r"]>=2.5
    # tp curto: alvo nao chega 2,5R -> barra mesmo forte
    p2=carrega(tp_pct=0.6)[0]
    ok,m,_=validar_regra_2r(p2,0.10,saldo_usdt=4725.91)
    assert not ok and "2R" in m
    # CEO declara travavel baixo -> barra
    p3=carrega(ganho_travavel_r=1.5)[0]
    ok,m,_=validar_regra_2r(p3,0.10,saldo_usdt=4725.91)
    assert not ok and "travavel" in m

def test_avaliar_plano_2r_e_teto2_geral():
    p=carrega()[0]
    ok,_,_=avaliar_plano(p,5.595,1.86,0.004,0.10,score=2,
                         agora_ts=time.time(),saldo_usdt=4725.91)
    assert ok
    ok,m,_=avaliar_plano(p,5.595,1.86,0.004,0.10,score=2,
                         abertas_lados=["LONG","BUY"],agora_ts=time.time(),
                         saldo_usdt=4725.91)
    assert not ok and "teto 2" in m

def test_stop_regra_2r():
    r=6.0
    assert stop_regra_2r(3.0,-6.0,r)==-6.0      # <1R sem trava lucro
    assert stop_regra_2r(3.0,1.0,r)==0.0        # degrau miudo cortado
    assert stop_regra_2r(6.0,-6.0,r)==0.0       # BE so apos +1R
    assert stop_regra_2r(9.0,0.0,r)==6.0        # trailing 1,5R trava +1R
    assert stop_regra_2r(15.0,6.0,r)==12.0      # pico 2,5R trava 2R

def test_loop_regra_2r():
    src=(Path(__file__).resolve().parents[1]/"bot_telegram_loop.py").read_text(encoding="utf-8")
    assert "regra 2R: R = perda maxima REAL" in src
    assert "be_gatilho = 1.00 * _r_be" in src
    assert "saldo_usdt=saldo_usdt" in src
    assert "_pnl_pico >= 6.00" not in src  # forte $6/$4 substituida

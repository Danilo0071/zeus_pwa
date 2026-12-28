import json, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "agentes"))
from zeus_plano_exec import carregar_planos_exec, avaliar_plano

def plano(**kw):
    base = {"par":"AVAXUSDT","lado":"BUY","zona_min":5.58,"zona_max":5.61,
            "stop_pct":1.2,"tp_pct":3.8,"margem_pct":10,"vol_min":1.2,
            "balcao":"forte","origem":"manual_muse","validado_muse":True,
            "expira_em":"2999-01-01T00:00:00+00:00"}
    base.update(kw); return base

def carrega(**kw):
    return carregar_planos_exec(json.dumps({"planos":[plano(**kw)]}))

def test_forte_carrega_margem10_vol12():
    ps = carrega(vol_min=1.0)
    assert len(ps)==1 and ps[0]["balcao"]=="forte"
    assert ps[0]["margem_max_pct"]==10 and ps[0]["vol_min"]==1.2

def test_forte_margem_errada_descarta():
    assert carrega(margem_pct=5)==[]
    assert carrega(stop_pct=0.8)==[]

def test_forte_gates():
    p = carrega()[0]
    # vol>=1,50 dispensa catalisador; RRliq 3,38
    ok,_,rr = avaliar_plano(p,5.595,1.86,0.004,0.10,score=2,agora_ts=time.time())
    assert ok and rr>=2.2
    # vol 1,30 sem catalisador/anomalia barra
    ok,m,_ = avaliar_plano(p,5.595,1.30,0.004,0.10,score=2,agora_ts=time.time())
    assert not ok and "catalisador" in m
    # vol 1,30 com catalisador passa
    p2 = carrega(catalisador=True)[0]
    ok,_,_ = avaliar_plano(p2,5.595,1.30,0.004,0.10,score=2,agora_ts=time.time())
    assert ok
    # funding adverso >0,05 barra
    ok,m,_ = avaliar_plano(p,5.595,1.86,0.06,0.10,score=2,agora_ts=time.time())
    assert not ok and "funding" in m
    # teto 2 mesma direcao
    ok,m,_ = avaliar_plano(p,5.595,1.86,0.004,0.10,score=2,
                           abertas_lados=["LONG","BUY"],agora_ts=time.time())
    assert not ok and "teto 2" in m

def test_forte_rr_minimo_22():
    p = carrega(tp_pct=3.0)[0]  # RRliq ~2,24? (3-0,1)/(1,2+0,1)=2,23 passa
    ok,_,_ = avaliar_plano(p,5.595,1.86,0.004,0.10,score=2,agora_ts=time.time())
    assert ok
    p = carrega(tp_pct=2.9)[0]  # 2,15 barra
    ok,m,_ = avaliar_plano(p,5.595,1.86,0.004,0.10,score=2,agora_ts=time.time())
    assert not ok and "RR" in m

def test_loop_forte_spread_escada_margem_total():
    src = (Path(__file__).resolve().parents[1]/"bot_telegram_loop.py").read_text(encoding="utf-8")
    assert "MARGEM_TOTAL_MAX_PCT = 0.30" in src
    assert '_spread_max = 0.10 if plano.get("balcao") == "forte"' in src
    assert 'entrada_balcao", simbolo)) == "forte" and _pnl_pico >= 6.00' in src
    assert "stop_novo = max(stop_novo, _pnl_pico - 4.00)" in src
    assert 'balcao=ctx.get("balcao")' in src

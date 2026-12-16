import json, pathlib, sys, time
ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "agentes"))
import zeus_plano_exec as pe
import zeus_vigia as v

def test_seis_planos_todos_executaveis():
    # 6 planos vigentes: max 4 truncava ARB/LTC (mira sem execucao)
    planos = [{"par": p, "lado": "BUY", "zona_min": 1, "zona_max": 2,
               "stop_pct": 1.5, "tp_pct": 3.3, "margem_max_pct": 25,
               "vol_min": 0.85, "motivo": "x"}
              for p in ("XMRUSDT","ENAUSDT","EULUSDT","INJUSDT",
                        "ARBUSDT","LTCUSDT")]
    out = pe.carregar_planos_exec(json.dumps({"planos": planos}),
                                  agora_ts=time.time())
    assert [p["par"] for p in out] == [p["par"] for p in planos]

def test_gates_intactos_vol_rr():
    plano = {"par":"ENAUSDT","lado":"BUY","zona_min":0.0995,
             "zona_max":0.1005,"stop_pct":1.5,"tp_pct":3.3,
             "margem_max_pct":25,"vol_min":0.85}
    ok,_,rr = pe.avaliar_plano(plano, 0.1004, 0.90, -0.0003, 0.10, score=2)
    assert ok and rr >= 1.8
    ok, motivo, _ = pe.avaliar_plano(plano, 0.1004, 0.50, 0.0, 0.10, score=2)
    assert not ok and "volume" in motivo  # vol<0,85 segue barrando

def test_candidato_plano_traz_vol_rr():
    analise = {"score_tecnico":0,"componentes":{},"preco":100.0,
               "funding_pct":0.0,"vol_ratio":1.1,"rsi_15m":55,
               "ema200_dist_pct":1.0,"atr_15m_pct":0.8,
               "dist_resistencia_72h_pct":4.0,"dist_suporte_72h_pct":4.0,
               "dist_resistencia_pct":4.0,"dist_suporte_pct":4.0}
    ou, oa = v.buscar_universo_24h, v.analisar_par
    v.buscar_universo_24h = lambda h, volume_min_usdt=None: (
        [{"par":"ENAUSDT","preco":100.0,"variacao_24h_pct":1.0,
          "volume_24h_usdt":50_000_000.0,"funding_pct":0.0}], False)
    v.analisar_par = lambda h, par, agora=None: analise
    try:
        r = v.varredura_leque_20min(
            None, ["XMRUSDT","ENAUSDT"], "grupo", agora=1_000_000,
            planos=[{"par":"ENAUSDT","lado":"BUY","zona_min":99.5,
                     "zona_max":100.5,"motivo":"reteste"}])
    finally:
        v.buscar_universo_24h, v.analisar_par = ou, oa
    c = r["candidatos"][0]
    assert c["vol_ratio"] == 1.1 and c["rr_liq"] >= 1.8

def test_vol_fresco_no_codigo():
    bot = (ROOT / "bot_telegram_loop.py").read_text()
    vig = (ROOT / "agentes" / "zeus_vigia.py").read_text()
    assert "real_fresco" in bot and "_frac >= 0.2" in bot
    assert "_frac >= 0.2" in vig

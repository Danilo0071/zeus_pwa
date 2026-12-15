import pathlib, sys
ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "agentes"))
import zeus_vigia as v

def _analise(score, vol, dist_res, dist_sup, dist_res72=None, preco=100.0):
    return {"score_tecnico": score, "componentes": {}, "preco": preco,
            "funding_pct": 0.0, "vol_ratio": vol, "rsi_15m": 55,
            "ema200_dist_pct": 1.0, "atr_15m_pct": 0.8,
            "dist_resistencia_pct": dist_res, "dist_suporte_pct": dist_sup,
            "dist_resistencia_72h_pct": dist_res72,
            "dist_suporte_72h_pct": None}

def _rodar(analises, planos=None):
    universo = [{"par": p, "preco": 100.0, "variacao_24h_pct": 4.0,
                 "volume_24h_usdt": 50_000_000.0, "funding_pct": 0.0}
                for p in analises]
    orig_u, orig_a = v.buscar_universo_24h, v.analisar_par
    v.buscar_universo_24h = lambda http_get, volume_min_usdt=None: (universo, False)
    v.analisar_par = lambda http_get, par, agora=None: analises.get(par, _analise(0, 1.0, 1.0, 1.0))
    try:
        return v.varredura_leque_20min(None, ["XMRUSDT", "ENAUSDT"], "grupo",
                                       agora=0, planos=planos)
    finally:
        v.buscar_universo_24h, v.analisar_par = orig_u, orig_a

def test_rr_usa_alvo_72h_nao_maxima_20h():
    # resistencia 20h colada (1,5%) matava o RR; alvo 72h 4% passa
    r = _rodar({"BTCUSDT": _analise(2, 1.2, 1.5, 1.0, dist_res72=4.0)})
    assert [c["par"] for c in r["candidatos"]] == ["BTCUSDT"]
    assert r["candidatos"][0]["rr_liq"] >= 1.8

def test_plano_moeda_do_leque_na_zona_vira_candidato():
    planos = [{"par": "ENAUSDT", "lado": "BUY", "zona_min": 99.0,
               "zona_max": 101.0, "motivo": "reteste"}]
    r = _rodar({"ENAUSDT": _analise(0, 1.0, 3.0, 3.0)}, planos=planos)
    assert [c["par"] for c in r["candidatos"]] == ["ENAUSDT"]
    assert r["candidatos"][0]["origem"] == "plano_armado"

def test_gate_contagem_explica_vazio():
    r = _rodar({"ETHUSDT": _analise(4, 0.5, 1.0, 5.0)})
    assert r["candidatos"] == []
    assert r["gate_contagem"].get("volume", 0) >= 1

def test_universo_e_analise_amplos():
    assert v.VARREDURA_VOLUME_MIN_USDT <= 500000.0
    assert v.VARREDURA_TOP_ANALISE >= 40

def test_planos_max_cobre_planos_armados():
    assert v.PLANOS_MAX >= 6

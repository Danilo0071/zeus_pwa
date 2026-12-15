import pathlib, sys
ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "agentes"))
import zeus_vigia as v

def _analise(score=2, vol=1.2, preco=100.0):
    return {"score_tecnico": score, "componentes": {}, "preco": preco,
            "funding_pct": 0.0, "vol_ratio": vol, "rsi_15m": 55,
            "ema200_dist_pct": 1.0, "atr_15m_pct": 0.8,
            "dist_resistencia_pct": 4.0, "dist_suporte_pct": 4.0,
            "dist_resistencia_72h_pct": 4.0, "dist_suporte_72h_pct": 4.0}

def _rodar(universo, analises, planos=None, catalisadores=None):
    ou, oa = v.buscar_universo_24h, v.analisar_par
    v.buscar_universo_24h = lambda http_get, volume_min_usdt=None: (universo, False)
    v.analisar_par = lambda http_get, par, agora=None: analises.get(par, _analise(0, 1.0))
    try:
        return v.varredura_leque_20min(None, ["XMRUSDT", "ENAUSDT"], "grupo",
                                       agora=1_000_000, planos=planos,
                                       catalisadores=catalisadores)
    finally:
        v.buscar_universo_24h, v.analisar_par = ou, oa

def _uni(par, var=4.0, vol=50_000_000.0, preco=100.0):
    return {"par": par, "preco": preco, "variacao_24h_pct": var,
            "volume_24h_usdt": vol, "funding_pct": 0.0}

def test_escaneia_todas_demo_sem_corte_volume():
    assert v.VARREDURA_VOLUME_MIN_USDT == 0.0
    assert len(v.DEMO_TRADING_USDT) >= 562

def test_catalisador_quieto_antecipa_sem_mov24h():
    # moeda quieta (var 0,4%) com noticia forte: candidato antes do pump
    r = _rodar([_uni("LTCUSDT", var=0.4)], {"LTCUSDT": _analise(2, 1.2)},
               catalisadores=[{"par": "LTCUSDT", "sentimento": "positivo",
                               "tipo_evento": "noticia", "motivo": "ETF",
                               "ts": 999_000}])
    assert [c["par"] for c in r["candidatos"]] == ["LTCUSDT"]
    assert r["candidatos"][0]["catalisador"]["forte"]
    assert r["candidatos"][0]["plano_sugerido"]["margem_pct"] == 25

def test_catalisador_nao_fura_volume_rr():
    r = _rodar([_uni("LTCUSDT", var=0.4)], {"LTCUSDT": _analise(2, 0.5)},
               catalisadores=[{"par": "LTCUSDT", "sentimento": "positivo",
                               "tipo_evento": "noticia", "motivo": "ETF",
                               "ts": 999_000}])
    assert r["candidatos"] == []  # vol<0,85 barra mesmo com catalisador

def test_boato_fraco_e_noticia_velha_fora():
    cats = v.carregar_catalisadores([
        {"par": "LTCUSDT", "sentimento": "positivo", "tipo": "boato",
         "probabilidade": 40, "ts": 999_000},
        {"par": "ENAUSDT", "sentimento": "positivo", "tipo": "noticia",
         "ts": 1_000_000 - 7 * 3600}], agora=1_000_000)
    assert cats["LTCUSDT"]["forte"] is False
    assert "ENAUSDT" not in cats

def test_plano_fora_zona_vira_mira_com_distancia():
    planos = [{"par": "LTCUSDT", "lado": "BUY", "zona_min": 99.0,
               "zona_max": 99.5, "motivo": "reteste"}]
    r = _rodar([_uni("LTCUSDT", preco=100.0)], {"LTCUSDT": _analise(0, 1.0)},
               planos=planos)
    assert r["candidatos"] == []
    mira = [m for m in r["mira"] if m["par"] == "LTCUSDT"]
    assert mira and mira[0]["gate_faltante"] == "zona"
    assert 0.4 < mira[0]["distancia_zona_pct"] < 0.6
    assert r["importante"] and r["motivo_tipo"] == "mira_perto_zona"

def test_quase_la_um_gate_na_mira():
    r = _rodar([_uni("ETHUSDT")], {"ETHUSDT": _analise(4, 0.5)})
    assert any(m["par"] == "ETHUSDT" and m["gate_faltante"] == "volume"
               for m in r["mira"])

def test_via_quieta_liquida_entra_analise():
    # 30 pumps ocupariam top; moeda quieta liquida tem via propria
    universo = [_uni(p, var=8.0, vol=10_000_000.0) for p in
                list(v.DEMO_TRADING_USDT)[:30] if p.isascii()]
    universo.append(_uni("LTCUSDT", var=0.5, vol=900_000_000.0))
    r = _rodar(universo, {"LTCUSDT": _analise(3, 1.5)},
               catalisadores=[{"par": "LTCUSDT", "sentimento": "positivo",
                               "tipo_evento": "noticia", "motivo": "x",
                               "ts": 999_000}])
    assert r["escaneados_n"] == len(universo)
    assert "LTCUSDT" in [c["par"] for c in r["candidatos"]]

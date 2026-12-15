import pathlib, sys
ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "agentes"))
import zeus_vigia as v

def _analise(score, vol, dist_res, dist_sup, rsi=55, dist200=1.0):
    return {"score_tecnico": score, "componentes": {}, "preco": 100.0,
            "funding_pct": 0.0, "vol_ratio": vol, "rsi_15m": rsi,
            "ema200_dist_pct": dist200, "atr_15m_pct": 0.8,
            "dist_resistencia_pct": dist_res, "dist_suporte_pct": dist_sup}

def _rodar(analises):
    universo = [{"par": p, "preco": 100.0, "variacao_24h_pct": 4.0,
                 "volume_24h_usdt": 50_000_000.0, "funding_pct": 0.0}
                for p in analises]
    orig_u, orig_a = v.buscar_universo_24h, v.analisar_par
    v.buscar_universo_24h = lambda http_get, volume_min_usdt=None: (universo, False)
    v.analisar_par = lambda http_get, par, agora=None: analises.get(par, _analise(0, 1.0, 1.0, 1.0))
    try:
        return v.varredura_leque_20min(None, ["XMRUSDT", "ENAUSDT"], "grupo", agora=0)
    finally:
        v.buscar_universo_24h, v.analisar_par = orig_u, orig_a

def test_bom_score2_vol_rr_entra():
    r = _rodar({"BTCUSDT": _analise(2, 1.2, 4.0, 1.0)})
    assert [c["par"] for c in r["candidatos"]] == ["BTCUSDT"]
    assert r["candidatos"][0]["rr_liq"] >= 1.8
    assert r["candidatos"][0]["vol_ratio"] == 1.2

def test_pos_dump_vol_baixo_fora():
    r = _rodar({"ETHUSDT": _analise(-4, 0.5, 1.0, 5.0)})
    assert r["candidatos"] == []

def test_rr_curto_fora():
    r = _rodar({"SOLUSDT": _analise(4, 1.5, 1.5, 1.0)})
    assert r["candidatos"] == []

def test_esticado_fora():
    r = _rodar({"BNBUSDT": _analise(4, 1.5, 5.0, 1.0, rsi=78, dist200=7.0)})
    assert r["candidatos"] == []

def test_bot_vaga_livre_replaneja_e_varre_5min():
    bot = (ROOT / "bot_telegram_loop.py").read_text()
    assert "VIGIA_VARREDURA_INTERVALO_SEG = 300" in bot
    assert "len(abertos) < MAX_POSICOES_ABERTAS" in bot
    assert "and not abertos" not in bot.split("plano_fora_zona_replanejar")[0][-400:]

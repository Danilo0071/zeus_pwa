import importlib.util, pathlib
_p = pathlib.Path(__file__).resolve().parents[1] / "agentes" / "zeus_plano_exec.py"
_spec = importlib.util.spec_from_file_location("pe", _p)
pe = importlib.util.module_from_spec(_spec); _spec.loader.exec_module(pe)

MANUAL = {"par": "XMRUSDT", "lado": "BUY", "zona_min": 340.0,
          "zona_max": 350.0, "stop_pct": 1.5, "tp_pct": 4.5,
          "margem_max_pct": 40, "vol_min": 0.85, "motivo": "tese",
          "expira_em": None, "origem": None, "catalisador": False}
AUTO = dict(MANUAL, origem="auto")

def test_localizacao():
    assert pe.motivo_localizacao("BUY", 6, 70)
    assert pe.motivo_localizacao("BUY", 0, 50, ema200_dist_pct=3.5)
    assert pe.motivo_localizacao("SELL", -6, 30)
    assert pe.motivo_localizacao("SELL", 0, 50, ema200_dist_pct=-3.5)
    assert pe.motivo_localizacao("BUY", -2, 45) is None
    assert pe.motivo_localizacao("BUY", 6, 70, catalisador=True) is None

def test_manual_score_contra_executa():
    # XMR 15/12 score-2 / INJ score-4: manual na zona+vol+funding+RR
    ok, m, rr = pe.avaliar_plano(MANUAL, 345.0, 1.2, 0.0, 0.10, score=-4)
    assert ok and rr >= 1.8
    ok, m, _ = pe.avaliar_plano(MANUAL, 345.0, 1.2, 0.0, 0.10, score=None)
    assert ok

def test_auto_exige_score():
    ok, m, _ = pe.avaliar_plano(AUTO, 345.0, 1.2, 0.0, 0.10, score=-2)
    assert not ok and "auto exige" in m
    ok, m, _ = pe.avaliar_plano(AUTO, 345.0, 1.2, 0.0, 0.10, score=2)
    assert ok

def test_manual_gates_mantidos():
    ok, m, _ = pe.avaliar_plano(MANUAL, 345.0, 0.5, 0.0, 0.10, score=3)
    assert not ok and "volume" in m
    ok, m, _ = pe.avaliar_plano(MANUAL, 345.0, 1.2, 0.20, 0.10, score=3)
    assert not ok and "funding" in m
    ok, m, _ = pe.avaliar_plano(MANUAL, 345.0, 1.2, 0.0, 0.10, score=3,
                                var_24h_pct=7, rsi=72)
    assert not ok and "localizacao" in m

def test_anti_churn():
    assert pe.motivo_anti_churn(2)
    assert pe.motivo_anti_churn(1) is None
    assert pe.motivo_anti_churn(3, catalisador=True) is None
    ok, m, _ = pe.avaliar_plano(MANUAL, 345.0, 1.2, 0.0, 0.10,
                                score=3, stops_hoje=2)
    assert not ok and "anti_churn" in m

def test_segunda_direcao():
    assert pe.motivo_segunda_direcao("BUY", ["BUY"], score=2)
    assert pe.motivo_segunda_direcao("BUY", ["BUY"], score=3) is None
    assert pe.motivo_segunda_direcao("BUY", ["SELL"], score=0) is None
    assert pe.motivo_segunda_direcao("SELL", ["SHORT"], score=-2)
    assert pe.motivo_segunda_direcao("BUY", ["LONG"], score=0,
                                     catalisador=True) is None
    ok, m, _ = pe.avaliar_plano(MANUAL, 345.0, 1.2, 0.0, 0.10,
                                score=2, abertas_lados=["BUY"])
    assert not ok and "segunda_direcao" in m

def test_manual_nao_recentra():
    cand = {"par": "XMRUSDT", "lado": "BUY", "preco": 360.0,
            "score_tecnico": 3, "vol_ratio": 1.2, "funding_pct": 0.0,
            "stop_pct": 1.5, "tp_pct": 4.5}
    finais, _ = pe.reconciliar_planos([dict(MANUAL)], [cand],
                                      precos={"XMRUSDT": 360.0},
                                      vagas_livres=1)
    assert finais[0]["zona_max"] == 350.0

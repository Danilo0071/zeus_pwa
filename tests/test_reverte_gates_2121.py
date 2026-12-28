"""Danilo 21/12 20:23: playbook 15/12 + escada + A+ RR1,45 direto."""
import ast
import importlib.util
import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location(
    "zeus_plano_exec", ROOT / "agentes" / "zeus_plano_exec.py")
z = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(z)


def _plano(**extra):
    item = {"par": "ICNTUSDT", "lado": "SELL", "zona_min": 0.4444,
            "zona_max": 0.4462, "stop_pct": 0.6, "tp_pct": 1.5,
            "margem_pct": 10.0, "vol_min": 0.85,
            "expira_em": "2027-01-01T00:00:00-03:00",
            "origem": "manual_muse"}
    item.update(extra)
    return z.carregar_planos_exec({"planos": [item]})[0]


def test_gates_pos_1512_nao_vetam_principal():
    # localizacao fundo + anti-churn + segunda direcao + score fraco:
    # nenhum veta; zona/vol/funding/RR do playbook mandam.
    ok, mot, rr = z.avaliar_plano(
        _plano(), 0.4453, 1.0, 0.01, 0.10, score=1,
        var_24h_pct=-9.0, rsi=20, ema200_dist_pct=-5.0,
        stops_hoje=3, abertas_lados=["SELL"])
    assert ok and rr >= 1.8, mot


def test_pinga_legado_rr18_vira_principal_e_entra():
    p = _plano(balcao="pinga")
    assert p["balcao"] is None
    ok, mot, _ = z.avaliar_plano(p, 0.4453, 1.0, 0.01, 0.10, score=-4)
    assert ok, mot


def test_pinga_rr_baixo_rejeicao_visivel():
    p = _plano(balcao="pinga", tp_pct=1.35)  # RRliq 1,786 < 1,8
    assert p["balcao"] == "pinga"
    ok, mot, _ = z.avaliar_plano(p, 0.4453, 1.0, 0.01, 0.10, score=-4)
    assert not ok and "pinga aposentado" in mot


def test_a_mais_rr145_direto_com_catalisador():
    p = _plano(balcao="grande", stop_pct=1.5, tp_pct=2.42,
               catalisador=True)
    ok, mot, rr = z.avaliar_plano(p, 0.4453, 1.0, 0.01, 0.10, score=-2)
    assert ok and abs(rr - 1.45) < 1e-9, mot


def test_a_mais_sem_catalisador_nem_anomalia_barra():
    p = _plano(balcao="grande", stop_pct=1.5, tp_pct=2.42,
               fallback_caca=True)
    ok, mot, _ = z.avaliar_plano(p, 0.4453, 1.0, 0.01, 0.10, score=-2)
    assert not ok and "catalisador datado ou anomalia" in mot


def test_caca_145_sem_esperar_8h_e_sem_fallback():
    cand = {"par": "TAUSDT", "lado": "SELL", "preco": 0.10,
            "score_tecnico": -3, "vol_ratio": 1.2, "funding_pct": 0.01,
            "stop_pct": 1.5, "tp_pct": 2.42, "variacao_24h_pct": 2.0,
            "rsi": 60, "ema200_dist_pct": 1.0}
    plano, mot = z.escolher_caca_a_mais(
        [cand], calendario={"TAUSDT": {"tipo": "unlock"}})
    assert plano["balcao"] == "grande" and plano["catalisador"] is True, mot
    assert plano["margem_max_pct"] >= 25.0
    plano2, mot2 = z.escolher_caca_a_mais([cand])
    assert plano2 is None and "catalisador/anomalia" in mot2


def test_candidato_score1_principal():
    plano, mot = z.candidato_para_plano({
        "par": "SOLUSDT", "lado": "BUY", "preco": 57.5,
        "score_tecnico": 1, "vol_ratio": 1.0, "funding_pct": 0.0,
        "stop_pct": 0.8, "tp_pct": 1.72, "variacao_24h_pct": 8.0,
        "rsi": 80, "ema200_dist_pct": 5.0, "stops_hoje": 3,
        "abertas_lados": ["BUY"]})
    assert plano is not None, mot


def _bot_funcoes():
    tree = ast.parse((ROOT / "bot_telegram_loop.py").read_text())
    nomes = {"_stop_protecao_1r", "avaliar_degraus", "decidir_saida_degraus"}
    nodes = [n for n in tree.body
             if isinstance(n, ast.FunctionDef) and n.name in nomes]
    g = {"math": __import__("math"), "STEP_SIZE_USDT": 2.0,
         "STEP_BUFFER_USDT": 0.2, "QUICK_TP_CAP_USDT": 0.0,
         "BE_GATILHO_USDT": 1.2, "BE_STOP_USDT": 0.6}
    exec(compile(ast.Module(body=nodes, type_ignores=[]), "bot", "exec"), g)
    return g


def test_escada_regra_2r_trailing_15r():
    g = _bot_funcoes()
    r = 10.0
    # regra 2R: pico 1,69R trailing dist 0,5R trava 1,19R (>=+1R)
    stop = g["_stop_protecao_1r"](16.9, -10.0, r)
    assert abs(stop - 11.9) < 1e-9
    assert g["decidir_saida_degraus"](11.8, stop, r) == "STEP_TRAILING_TP"
    # abaixo de +1R nao trava lucro; BE so apos +1R
    assert g["_stop_protecao_1r"](5.9, -10.0, r) == -10.0
    assert g["_stop_protecao_1r"](10.0, -10.0, r) == 0.0


def test_spread_e_tamanho_forte_no_codigo():
    bot = (ROOT / "bot_telegram_loop.py").read_text()
    assert "MAX_SPREAD_PCT = 0.15" in bot
    assert "float(margem_max_pct) >= 20" in bot
    assert "risco_usdt = min(risco_usdt, saldo_usdt * 0.004)" in bot
    vigia = (ROOT / "agentes" / "zeus_vigia.py").read_text()
    assert "VARREDURA_SCORE_MIN = 1" in vigia


def test_stop_principal_minimo_1pct_tp_proporcional():
    p = _plano(balcao="pinga")  # ICNT stop0,6 tp1,5 -> principal
    assert p["stop_pct"] == 1.0 and abs(p["tp_pct"] - 2.5) < 1e-9
    ok, mot, rr = z.avaliar_plano(p, 0.4453, 1.0, 0.01, 0.10, score=-4)
    assert ok and rr >= 1.8, mot
    bot = (ROOT / "bot_telegram_loop.py").read_text()
    # Danilo 23/12: cerca religada (so perda -0,35R -> -0,50R)
    assert "stop_novo = _stop_cercar_prejuizo(pnl, stop_novo, r_usdt)" in bot


def test_todos_itens_auditoria_1512():
    bot = (ROOT / "bot_telegram_loop.py").read_text()
    assert "MARGEM_TOTAL_MAX_PCT = 0.30" in bot  # Danilo 28/12: 3 vagas forte margem10
    assert "SCORE_FORTE = 1" in bot
    assert "EXIGIR_EMA200_1H = False" in bot
    assert "EXIGIR_TENDENCIA_ALINHADA = False" in bot
    assert "COOLDOWN_APOS_STOP_SEG = 60" in bot

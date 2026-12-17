import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "agentes"))
from zeus_plano_exec import avaliar_plano

PLANO = {"par": "INJUSDT", "lado": "BUY", "zona_min": 4.71,
         "zona_max": 4.79, "stop_pct": 1.5, "tp_pct": 4.5,
         "margem_max_pct": 20, "vol_min": 0.85}

def test_score_fraco_nao_executa():
    ok, mot, _ = avaliar_plano(PLANO, 4.765, 4.51, -0.0039, 0.10, score=1)
    assert not ok and "nao confirma" in mot

def test_score_contra_nao_executa():
    ok, mot, _ = avaliar_plano(PLANO, 4.765, 2.0, 0.0, 0.10, score=-2)
    assert not ok

def test_score_confirmando_executa():
    ok, mot, rr = avaliar_plano(PLANO, 4.765, 1.48, 0.0038, 0.10, score=4)
    assert ok and rr >= 1.8

def test_catalisador_libera_fraco():
    ok, _, _ = avaliar_plano(PLANO, 4.765, 1.48, 0.0, 0.10,
                             score=1, catalisador=True)
    assert ok

def test_sell_confirmando():
    p = dict(PLANO, lado="SELL")
    ok, _, _ = avaliar_plano(p, 4.765, 1.48, 0.0, 0.10, score=-3)
    assert ok
    ok2, _, _ = avaliar_plano(p, 4.765, 1.48, 0.0, 0.10, score=-1)
    assert not ok2

def test_cerca_grande_como_normal():
    import ast
    src = open(os.path.join(os.path.dirname(__file__), "..",
                            "bot_telegram_loop.py")).read()
    ns = {}
    for n in ast.parse(src).body:
        if isinstance(n, ast.FunctionDef) and n.name in (
                "_stop_cercar_prejuizo", "_stop_protecao_1r"):
            exec(compile(ast.Module([n], []), "x", "exec"), ns)
    # XMR R=14: cerca dispara -1,40 stop -2,00 (nao -4,90/-7,00)
    assert ns["_stop_cercar_prejuizo"](-1.50, -14.0, 14.0) == -2.0
    # trailing arma em 0,60*4=2,40: pico 2,57 trava 2,57-1,40=1,17
    assert abs(ns["_stop_protecao_1r"](2.57, -14.0, 14.0) - 1.17) < 1e-9

import ast, time
from pathlib import Path
from agentes.zeus_plano_exec import avaliar_plano

SRC = Path(__file__).resolve().parents[1] / "bot_telegram_loop.py"

def _bloqueio(estado):
    tree = ast.parse(SRC.read_text())
    fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "_bloqueio_entrada")
    ns = {"time": time, "carregar_estado": lambda: estado, "_pausa_manual": False,
          "_k": lambda a, b: f"{a}_{b}", "MAX_TRADES_DIA": 0, "MAX_TRADES_HORA": 0,
          "LIMITE_PERDA_DIA_PCT": 99, "_ultimo_log_teto_contagem_ts": 0.0, "log": lambda *a: None}
    exec(compile(ast.Module([fn], []), str(SRC), "exec"), ns)
    return ns["_bloqueio_entrada"]

def test_link_manual_zona_executa_com_pausa_ativa():
    estado = {"pausa_ate": time.time() + 3240, "entradas_ts": []}
    b = _bloqueio(estado)
    assert "Pausa por perdas" in b(4676.73, {}, "LINKUSDT")
    assert b(4676.73, {}, "LINKUSDT", ignorar_pausa_perdas=True) is None
    plano = {"par": "LINKUSDT", "lado": "BUY", "zona_min": 6.80, "zona_max": 6.90,
             "stop_pct": 3.4, "tp_pct": 8.8, "margem_max_pct": 20, "vol_min": 0.85}
    ok, motivo, rr = avaliar_plano(plano, 6.802, 1.70, 0.0100, 0.11, score=-4,
                                   catalisador=True, var_24h_pct=-2.29, rsi=31.1,
                                   ema200_dist_pct=-5.46, stops_hoje=0, abertas_lados=[])
    assert ok and rr >= 1.8, (motivo, rr)

def test_cooldown_e_pausa_manual_intactos():
    estado = {"pausa_ate": time.time() + 3240, "cooldown_ate_LINKUSDT": time.time() + 600,
              "entradas_ts": []}
    b = _bloqueio(estado)
    assert "Cooldown" in b(4676.73, {}, "LINKUSDT", ignorar_pausa_perdas=True)

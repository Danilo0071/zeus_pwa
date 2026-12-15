import ast, pathlib, time
ROOT = pathlib.Path(__file__).resolve().parents[1]
SRC = (ROOT / "bot_telegram_loop.py").read_text()

def _funcs(*names):
    tree = ast.parse(SRC)
    nodes = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in names]
    assert len(nodes) == len(names), names
    return nodes

def _env():
    eventos = []
    class Mod:
        @staticmethod
        def registrar(job_id, simbolo, lado, gate, motivo, valores, gravar, notificar):
            return {"job_id": job_id, "simbolo": simbolo, "lado": lado,
                    "gate": gate, "motivo": motivo, "valores": valores}
    env = {"time": time, "_NAO_EXEC_MOD": Mod,
           "_grupo_anexar_lista_estudos": lambda *a: True,
           "_tg_enviar_com_voz": lambda m: True,
           "_seguro": lambda fn, *a: fn(*a),
           "_ponte_trade_evento": lambda ev, dados: eventos.append((ev, dados)),
           "_NAO_EXEC_PONTE_TS": {}, "MAX_SPREAD_PCT": 0.15,
           "_spread_pct": lambda par: 0.42}
    code = ast.Module(body=_funcs("_registrar_nao_execucao", "_plano_valores"), type_ignores=[])
    exec(compile(code, "bot", "exec"), env)
    return env, eventos

def test_nao_execucao_visivel_ponte_throttle_5min():
    env, eventos = _env()
    vals = {"preco_demo": 0.02, "zona_min": 0.0199, "zona_max": 0.0203,
            "spread_pct": 0.42, "vol_ratio": 1.46, "rr_liq": 2.93}
    env["_registrar_nao_execucao"]("PLANO-FHE-1", "FHEUSDT", "BUY", "spread", "spread demo largo", vals)
    env["_registrar_nao_execucao"]("PLANO-FHE-2", "FHEUSDT", "BUY", "spread", "spread demo largo", vals)
    assert len(eventos) == 1  # throttle 5min mesmo simbolo+gate
    ev, dados = eventos[0]
    assert ev == "nao_execucao" and dados["gate"] == "spread"
    assert dados["preco_demo"] == 0.02 and dados["spread_pct"] == 0.42
    assert dados["vol_ratio"] == 1.46 and dados["rr_liq"] == 2.93
    # gate diferente nao e mascarado pelo throttle
    env["_registrar_nao_execucao"]("PLANO-FHE-3", "FHEUSDT", "BUY", "bloqueio", "x", vals)
    assert len(eventos) == 2

def test_plano_valores_preco_demo_zona_spread_vol_rr():
    env, _ = _env()
    plano = {"par": "FHEUSDT", "zona_min": 0.0199, "zona_max": 0.0203,
             "vol_min": 0.85, "margem_max_pct": 20, "stop_pct": 1.6, "tp_pct": 4.5}
    v = env["_plano_valores"](plano, 0.02, {"preco_real": 0.021, "vol_ratio": 1.24,
                                            "funding_pct": 0.005}, 2.88)
    assert v["preco_demo"] == 0.02 and v["preco_real"] == 0.021
    assert v["zona_min"] == 0.0199 and v["spread_pct"] == 0.42
    assert v["vol_ratio"] == 1.24 and v["rr_liq"] == 2.88

def test_spread_gate_e_preco_demo_no_codigo():
    assert "_sp > MAX_SPREAD_PCT" in SRC
    assert '"spread",' in SRC and "spread DEMO" in SRC
    assert "preco = preco or sinal.get" not in SRC  # zona so preco demo
    assert "sem_preco_demo" in SRC
    assert "_PLANO_AVISO_TS.get(_chave, 0) < 300" in SRC

def test_travas_intactas():
    assert 'BINANCE_USE_DEMO = os.getenv("BINANCE_USE_DEMO", "true")' in SRC
    assert "saldo_usdt * 0.004" in SRC
    assert "kill-switch" in SRC.lower()
    assert 'MAX_SPREAD_PCT = float(os.getenv("MAX_SPREAD_PCT", "0.15"))' in SRC

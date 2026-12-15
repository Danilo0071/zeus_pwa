import ast, pathlib, time
ROOT = pathlib.Path(__file__).resolve().parents[1]
BOT = (ROOT / "bot_telegram_loop.py").read_text()

def _helper():
    tree = ast.parse(BOT)
    nodes = [n for n in tree.body if isinstance(n, ast.FunctionDef)
             and n.name == "_evento_trade_duplicado"]
    assert len(nodes) == 1
    ns = {"time": time, "_EVENTO_TRADE_DEDUP": {},
          "_EVENTO_TRADE_DEDUP_JANELA": {"breakeven": 1800}}
    exec(compile(ast.Module(body=nodes, type_ignores=[]), "bot", "exec"), ns)
    return ns["_evento_trade_duplicado"]

def test_causa_rounding_nao_rearma():
    be_stop = 0.25 * 14.041302          # XMR 15/12: 3.5103255
    salvo = round(be_stop, 6)           # 3.510325 (5e-7 abaixo)
    assert salvo < be_stop              # sem tolerancia rearmava todo tick
    assert not (salvo < be_stop - 1e-6) # com tolerancia, nao rearma
    assert "stop_novo < be_stop - 1e-6" in BOT

def test_dedup_breakeven_30min():
    dup = _helper()
    d = {"simbolo": "XMRUSDT", "lado": "LONG", "stop_usdt": 3.5103255}
    assert dup("breakeven", d, agora=1000) is False
    assert dup("breakeven", d, agora=1018) is True   # seq seguinte ~18s: suprime
    assert dup("breakeven", d, agora=2000) is True
    assert dup("breakeven", d, agora=1000 + 1800) is False  # janela vencida

def test_dedup_nao_suprime_critico_nem_outra_moeda():
    dup = _helper()
    d = {"simbolo": "XMRUSDT", "lado": "LONG", "stop_usdt": 3.5103255}
    assert dup("breakeven", d, agora=1000) is False
    assert dup("saida", d, agora=1001) is False
    assert dup("stop", d, agora=1001) is False
    assert dup("breakeven", {**d, "simbolo": "ENAUSDT"}, agora=1001) is False
    assert dup("breakeven", {**d, "stop_usdt": 7.0}, agora=1001) is False

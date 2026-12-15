import ast, pathlib
src = (pathlib.Path(__file__).resolve().parents[1] / "bot_telegram_loop.py").read_text()
tree = ast.parse(src)
ns = {}
for node in tree.body:
    if isinstance(node, ast.FunctionDef) and node.name in ("_fechamento_urgente", "_parcial_devida"):
        exec(compile(ast.Module([node], []), "<bot>", "exec"), ns)

def test_step_trailing_urgente_mercado():
    assert ns["_fechamento_urgente"]("STEP_TRAILING_TP — degrau 1 travado em +19.06")

def test_breakeven_urgente():
    assert ns["_fechamento_urgente"]("BREAKEVEN_STOP — trava")

def test_quick_tp_nao_urgente_maker():
    assert not ns["_fechamento_urgente"]("QUICK_TP — teto")

def test_parcial_nao_roda_com_saida_devida_xmr():
    # XMR 15/12: pnl 17.95 <= stop 19.06, R 14.04 -> fecha tudo, sem parcial
    assert not ns["_parcial_devida"](17.9546, 19.06, 14.04, False)

def test_parcial_roda_acima_do_stop():
    assert ns["_parcial_devida"](23.75, 15.8, 14.04, False)

def test_parcial_nao_repete():
    assert not ns["_parcial_devida"](23.75, 15.8, 14.04, True)

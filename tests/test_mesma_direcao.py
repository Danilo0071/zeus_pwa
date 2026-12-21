import ast, os, pathlib
ROOT = pathlib.Path(__file__).resolve().parents[1]
SRC = (ROOT / "bot_telegram_loop.py").read_text()

def _consts():
    tree = ast.parse(SRC)
    vals = {}
    for node in tree.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            name = node.targets[0].id
            if name in ("MAX_OPEN_POSITIONS", "MAX_POSICOES_ABERTAS", "MAX_MESMA_DIRECAO"):
                vals[name] = ast.unparse(node.value)
    return vals

def _default_mesma_direcao(monkey_env=None):
    # avalia o default real do codigo sem importar o bot (nao executa loop)
    expr = _consts()["MAX_MESMA_DIRECAO"]
    env = {"os": os, "MAX_OPEN_POSITIONS": 3}
    old = os.environ.pop("MAX_MESMA_DIRECAO", None)
    try:
        if monkey_env is not None:
            os.environ["MAX_MESMA_DIRECAO"] = monkey_env
        return eval(expr, env)
    finally:
        os.environ.pop("MAX_MESMA_DIRECAO", None)
        if old is not None:
            os.environ["MAX_MESMA_DIRECAO"] = old

def _bloqueia(abertas_mesma_direcao, limite):
    # mesma condicao aplicada no ciclo (l.9122): >= limite barra
    return bool(limite) and abertas_mesma_direcao >= limite

def test_default_igual_max_posicoes():
    c = _consts()
    assert c["MAX_OPEN_POSITIONS"] == "3"  # Danilo 21/12: 2 pinga + 1 grande
    assert c["MAX_POSICOES_ABERTAS"] == "MAX_OPEN_POSITIONS"
    assert _default_mesma_direcao() == 3

def test_terceiro_long_permitido_quarto_barrado():
    limite = _default_mesma_direcao()
    assert not _bloqueia(1, limite)
    assert not _bloqueia(2, limite)   # 3a vaga (grande) mesma direcao entra
    assert _bloqueia(3, limite)       # 4o LONG barrado

def test_travas_intactas():
    assert 'BINANCE_USE_DEMO = os.getenv("BINANCE_USE_DEMO", "true")' in SRC
    assert "saldo_usdt * 0.004" in SRC          # teto perda 0,40%
    assert "kill-switch" in SRC.lower()

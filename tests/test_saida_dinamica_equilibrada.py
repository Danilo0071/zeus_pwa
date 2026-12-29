"""Danilo 29/12 15:45 Sim: saida dinamica equilibrada, teste 10-15 trades."""
import ast, pathlib
ROOT = pathlib.Path(__file__).resolve().parents[1]

def _fns(arquivo, nomes):
    src = (ROOT / arquivo).read_text(); tree = ast.parse(src); ns = {}
    for n in tree.body:
        if isinstance(n, ast.FunctionDef) and n.name in nomes:
            exec(compile(ast.Module([n], []), arquivo, "exec"), ns)
    return ns, src

NS, SRC = _fns("bot_telegram_loop.py", {"_corte_confirmado", "_stop_protecao_1r", "_stop_cercar_prejuizo"})
NS2, SRC2 = _fns("bot_telegram.py", {"_corte_confirmado"})
QUEDA = [(10, 10.1, 9.8, 9.9, 1), (9.9, 10.0, 9.5, 9.6, 1)]      # 2 contra + nova minima
ALTA = [(9.6, 10.0, 9.5, 9.9, 1), (9.9, 10.2, 9.8, 10.1, 1)]     # 2 contra SHORT + nova maxima
RUIDO = [(10, 10.1, 9.8, 9.9, 1), (9.9, 10.0, 9.85, 9.95, 1)]   # sem nova minima

def test_corte_confirmado_long_short():
    f = NS["_corte_confirmado"]
    assert f(-2.00, 4.0, 1200, QUEDA, "LONG") is True
    assert f(-2.00, 4.0, 1200, ALTA, "SHORT") is True
    assert NS2["_corte_confirmado"](-2.00, 4.0, 1200, QUEDA, "LONG") is True

def test_sem_confirmacao_nao_corta_em_menos2():
    f = NS["_corte_confirmado"]
    assert f(-2.50, 4.0, 1199, QUEDA, "LONG") is False   # <20min ruido inicial
    assert f(-2.50, 4.0, 3600, RUIDO, "LONG") is False   # sem nova minima
    assert f(-1.99, 4.0, 3600, QUEDA, "LONG") is False   # acima do limiar
    assert f(-1.60, 3.0, 3600, QUEDA, "LONG") is True    # -0,50R=1,50 manda
    assert f(-2.50, 4.0, 3600, None, "LONG") is False    # sem candles nao corta

def test_trailing_arma_075_recuo_045():
    f = NS["_stop_protecao_1r"]; R = 4.0
    assert f(0.74 * R, -R, R, 1.0) == -R                 # nao arma antes
    assert abs(f(0.75 * R, -R, R, 1.0) - 0.30 * R) < 1e-9
    assert abs(f(1.50 * R, -R, R, 1.0) - 1.05 * R) < 1e-9
    assert abs(f(2.00 * R, -R, R, 1.0) - 1.55 * R) < 1e-9

def test_cerca_absoluta_480_atras():
    f = NS["_stop_cercar_prejuizo"]
    assert f(-4.79, -14.0, 14.0) == -14.0
    assert f(-4.80, -14.0, 14.0) == -4.80
    assert "CORTE_CONFIRMADO" in SRC and "saida_dinamica" in SRC
    assert "CORTE_CONFIRMADO" in SRC2 and "0.75 * _r_usdt" in SRC2
    assert "be_gatilho = 0.75 * _r_be" in SRC

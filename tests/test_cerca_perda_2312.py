"""Danilo 23/12 08:21: so perda. Cerca -0,80R -> -0,95R, stop largo 1,5% (Danilo 23/12 12:00); margem plano 5
(nao dispara R grande >=20); escada lucro distancia intacta."""
import ast
import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[1]
BOT = (ROOT / "bot_telegram_loop.py").read_text()


def _fn(nome):
    tree = ast.parse(BOT)
    node = next(n for n in tree.body
                if isinstance(n, ast.FunctionDef) and n.name == nome)
    ns = {}
    exec(compile(ast.Module([node], []), "bot", "exec"), ns)
    return ns[nome]


def test_cerca_religada_na_vigilia():
    assert "stop_novo = _stop_cercar_prejuizo(pnl, stop_novo, r_usdt)" in BOT


def test_cerca_numeros_aprovados():
    f = _fn("_stop_cercar_prejuizo")
    r = 3.53  # perda maxima aprox. stop 1,5% margem_pct 5
    assert f(-0.34 * r, -r, r) == -r            # antes do gatilho: respiro
    assert f(-0.50 * r, -r, r) == -r            # -0,50R nao cerca mais
    assert f(-0.80 * r, -r, r) == -0.95 * r     # gatilho aperta p/ -3,35
    assert f(-3.0, -r, r) == -0.95 * r
    assert f(-2.0, 0.5, r) == 0.5               # stop positivo intacto


def test_margem5_nao_dispara_r_grande():
    # grande so com margem_max_pct >= 20; plano margem_pct 5 = R normal
    assert "float(margem_max_pct) >= 20" in BOT
    assert "RISCO_R_GRANDE_PCT" in BOT


def test_escada_lucro_intacta():
    # recuos 546 e BE 0,60R->0,25R sem mudanca nesta correcao
    assert "recuo = 0.45 if faixa < 1.5 else 0.38 if faixa < 2.0 else 0.32" in BOT
    assert "be_gatilho = 0.60 * _r_be" in BOT
    assert "be_stop = 0.25 * _r_be" in BOT


def test_fechar_manual_ponte():
    assert '== "FECHAR"' in BOT
    assert "FECHAR_MANUAL_PONTE" in BOT
    assert "fechar_posicao(" in BOT

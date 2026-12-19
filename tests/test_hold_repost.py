"""HOLD repost: job hold_escolha expira em 30 min e sai dos pendentes;
resultado tardio vira orfao (19/12: PT-20261219-001050-5BF3, postado
00:10, resultado ~11:30, nunca aplicado). Sem hold ativo, expirado o
job anterior, o bot reposta no mesmo dia. Spec Danilo 19/12: 30% de
4690,47 = 1407,14; limite -0,2% sobre 1563,17 = 1560,04; stake Lido
3,01% sobre 0,900184 ETH = 0,00007423 ETH/dia."""
import ast
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "bot_telegram_loop.py"


def _helper():
    tree = ast.parse(SRC.read_text())
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name == "_hold_deve_postar_escolha":
            ns = {}
            exec(compile(ast.Module([node], []), str(SRC), "exec"), ns)
            return ns["_hold_deve_postar_escolha"]
    raise AssertionError("helper _hold_deve_postar_escolha nao encontrado")


def test_reposta_quando_job_expirou_sem_hold():
    f = _helper()
    agora = 1_797_700_000.0
    # dia novo: posta
    assert f("2026-12-18", agora - 3600, "2026-12-19", agora) is True
    # mesmo dia, job de 10 min atras ainda vivo: nao reposta
    assert f("2026-12-19", agora - 600, "2026-12-19", agora) is False
    # mesmo dia, job expirado (>30 min): reposta
    assert f("2026-12-19", agora - 1801, "2026-12-19", agora) is True
    # estado legado 19/12: dia gravado sem ts: reposta
    assert f("2026-12-19", None, "2026-12-19", agora) is True
    assert f("2026-12-19", "lixo", "2026-12-19", agora) is True
    # nunca postou
    assert f(None, None, "2026-12-19", agora) is True


def test_spec_hold_eth_30():
    assert round(4690.47 * 0.30, 2) == 1407.14
    assert abs(1563.17 * (1 - 0.002) - 1560.04) < 0.01
    assert abs(0.900184 * 0.0301 / 365 - 0.00007423) < 1e-8

# -*- coding: utf-8 -*-
"""Danilo 28/12: R real (0,40% do notional), corte 10-15, FECHAR com retry."""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "agentes"))

from zeus_metricas_r import (  # noqa: E402
    agregar_expectativa, metricas_fechamento, shadow_saida_r)
from zeus_plano_exec import tp_minimo_geometria  # noqa: E402

BOT = (ROOT / "bot_telegram_loop.py").read_text(encoding="utf-8")


def test_metricas_em_r_real():
    m = metricas_fechamento(-6.86, 6.0, pico_pnl_usdt=3.64, vale_pnl_usdt=-6.86)
    assert m["pnl_r"] == round(-6.86 / 6.0, 6)
    assert m["mfe_r"] == round(3.64 / 6.0, 6)
    assert m["devolucao_pico_r"] == round((3.64 + 6.86) / 6.0, 6)
    assert metricas_fechamento(1.0, 0) is None
    assert metricas_fechamento(1.0, None) is None


def test_expectativa_corte_15():
    agg = agregar_expectativa([{"pnl_r": 1.8}] * 10 + [{"pnl_r": -1.0}] * 10)
    assert agg["n"] == 15
    assert agg["expectativa_r"] == round((5 * 1.8 - 10 * 1.0) / 15, 6)


def test_shadow_be_trailing_mesmo_risco():
    # Pico +2R, devolve: trava em pico-0,6R = +1,4R, sem ordem real.
    assert shadow_saida_r([0.2, 1.0, 2.0, 1.5, 1.4]) == {
        "pnl_r": 1.4, "motivo": "shadow_trailing"}
    assert shadow_saida_r([0.2, -1.2])["motivo"] == "shadow_stop"


def test_geometria_stop_largo():
    assert tp_minimo_geometria(1.5) == 3.0


def test_fechar_falha_retorna_false_p_retry():
    trecho = BOT.split('if str(veredito.get("acao") or "").upper() == "FECHAR":')[1]
    trecho = trecho.split("ok, erro, norm")[0]
    assert "return bool(_ok_f)" in trecho
    # Cerca/travas intactas: nada de risco US$20 nem cerca removida.
    assert "if pnl_liquido <= -4.80:" in BOT
    assert "return max(stop_atual, -6.00)" in BOT

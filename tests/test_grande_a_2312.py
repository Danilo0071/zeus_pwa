"""Danilo 23/12 18:22: margem ontem 22/12, sem teto comum 5."""
import pathlib
ROOT = pathlib.Path(__file__).resolve().parents[1]
BOT = (ROOT / "bot_telegram_loop.py").read_text()
def test_margem_ontem():
    assert 'min(float(plano["margem_max_pct"] or 5.0), 5.0)' not in BOT
    assert 'plano.get("balcao") == "grande" else plano["margem_max_pct"]' in BOT
def test_escada_intacta():
    # saida dinamica 29/12: trailing arma 0,75R recuo 0,45R
    assert "be_gatilho = 0.75 * _r_be" in BOT
    assert "CORTE_CONFIRMADO" in BOT

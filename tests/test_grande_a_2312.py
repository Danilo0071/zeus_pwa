"""Danilo 23/12 18:22: margem ontem 22/12, sem teto comum 5."""
import pathlib
ROOT = pathlib.Path(__file__).resolve().parents[1]
BOT = (ROOT / "bot_telegram_loop.py").read_text()
def test_margem_ontem():
    assert 'min(float(plano["margem_max_pct"] or 5.0), 5.0)' not in BOT
    assert 'plano.get("balcao") == "grande" else plano["margem_max_pct"]' in BOT
def test_escada_intacta():
    assert "recuo = 0.45 if faixa < 1.5 else 0.38 if faixa < 2.0 else 0.32" in BOT

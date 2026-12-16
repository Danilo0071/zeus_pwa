import ast,pathlib
src=(pathlib.Path(__file__).parents[1]/"bot_telegram_loop.py").read_text()
def test_plano_25_nao_grande():
    assert "float(margem_max_pct) >= 40" in src
    assert "float(margem_max_pct) > 20" not in src
def test_math():
    saldo=4683.84; r_normal=saldo*0.0008; margem=r_normal/0.015/2
    assert round(margem)==125  # nao 456

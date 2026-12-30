import pathlib
ROOT=pathlib.Path(__file__).parents[1]
JS=(ROOT/'zeus-app-fix.js').read_text()
PY_=(ROOT/'agentes/zeus_app_servidor.py').read_text()
def test_primeiro_pedaco_curto():
    assert 'pedacos.length===0?16:' in JS
def test_retry_prioritario_rapido_e_aquecimento():
    assert 'prioridade?150:800' in JS
    assert "baixarTtsGlobal('Já te respondo.',false,true)" in JS
def test_timeout_prioritario_servidor():
    assert '(4.0 if prioridade else 6.0)' in PY_

import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from agentes.zeus_avatar_drawer import estado_de, html_drawer, ESTADOS

def test_estados_da_fase_real():
    assert estado_de("ouvindo", ativo=True) == "ouvindo"
    assert estado_de("falando") == "falando"
    assert estado_de(None, tem_audio=True) == "falando"
    assert estado_de("pensando") == "trabalhando"
    assert estado_de("transcrevendo") == "trabalhando"
    assert estado_de(None, trabalhando=True) == "trabalhando"
    assert estado_de("desligado") == "ocioso"
    assert estado_de(None) == "ocioso"

def test_html_todos_estados_animado():
    for e in ESTADOS:
        h = html_drawer(e)
        assert f"zd-{e}" in h and "cabelo" in h and "boca" in h
    assert "zd-talk" in html_drawer("falando")
    assert "zd-type" in html_drawer("trabalhando")
    assert "laptop" in html_drawer("trabalhando")
    assert "zd-listen" in html_drawer("ouvindo")

def test_estado_invalido_cai_ocioso():
    assert "zd-ocioso" in html_drawer("xyz")

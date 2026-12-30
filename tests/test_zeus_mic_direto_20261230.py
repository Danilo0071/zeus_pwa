# -*- coding: utf-8 -*-
"""Mic iPhone fora do iframe (Danilo 30/12 20:55): dois iframes
aninhados no Streamlit barravam o microfone no Safari sem pedido de
permissao. Mesma tela limpa abre top-level com token no fragmento;
erro de mic vira status, nunca bolha duplicada."""
import pathlib
R = pathlib.Path(__file__).resolve().parent.parent
FIX = (R / "zeus-app-fix.js").read_text(encoding="utf-8", errors="ignore")
APP = (R / "app.py").read_text(encoding="utf-8", errors="ignore")
COMP = (R / "zeus_v35_componente/index.html").read_text(encoding="utf-8", errors="ignore")
LOAD = (R / "zeus-v35.html").read_text(encoding="utf-8", errors="ignore")

def test_pagina_direta_top_level():
    assert "window.top.location.replace" in COMP
    assert "zeus-v35.html?streamlit=1#t=" in COMP
    assert "Abrir o Zeus falando" in APP and "target='_top'" in APP

def test_token_fragmento_some_da_url():
    assert "[#&]t=(st1" in FIX
    assert "history.replaceState" in FIX

def test_erro_mic_sem_bolha():
    assert "o microfone nao abriu aqui dentro" not in FIX
    assert FIX.count("erroMicrofone();") == 4
    assert "microfone não abriu — toca no telefoninho" in FIX

def test_loader_v111():
    assert "VERSAO_FIX='111'" in LOAD

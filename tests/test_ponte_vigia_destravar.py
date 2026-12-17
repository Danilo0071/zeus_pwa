# -*- coding: utf-8 -*-
"""Bug 2026-12-17: validar_veredito descartava `destravar` no ramo
vigia_sugestao, entao o bot nunca destravava a vaga travada e o swap
ACEITAR era recusado em definir_vaga (ZEC travada + BNB aberta).
"""
from agentes.zeus_ponte_muse import validar_veredito


def test_destravar_preservado_com_vaga():
    ok, erro, norm = validar_veredito("vigia_sugestao", {
        "acao": "ACEITAR", "destravar": True,
        "vaga": {"par": "1000SHIBUSDT", "motivo": "spread provado"},
        "motivo": "troca vaga travada"})
    assert ok and erro is None
    assert norm["destravar"] is True
    assert norm["vaga"]["par"] == "1000SHIBUSDT"


def test_destravar_preservado_vaga_null():
    ok, erro, norm = validar_veredito("vigia_sugestao", {
        "acao": "IGNORAR", "destravar": True, "vaga": None,
        "motivo": "sem troca"})
    assert ok and erro is None
    assert norm["destravar"] is True
    assert norm["vaga"] is None


def test_destravar_ausente_e_false():
    ok, erro, norm = validar_veredito("vigia_sugestao", {
        "acao": "ACEITAR",
        "vaga": {"par": "BNBUSDT", "motivo": "manual na zona"},
        "motivo": "sem destrvar"})
    assert ok and erro is None
    assert norm["destravar"] is False

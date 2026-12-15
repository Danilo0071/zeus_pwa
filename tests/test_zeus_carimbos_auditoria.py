import importlib
import pytest


def _patch_registrar(monkeypatch, retorno):
    """Substitui ``agentes.zeus_carimbos_fluxo.registrar_fluxo`` por uma função
    que devolve ``retorno``.
    """
    def fake_registrar(preco_entrada, pico, preco_atual, **kw):
        return retorno
    monkeypatch.setattr(
        "agentes.zeus_carimbos_fluxo.registrar_fluxo",
        fake_registrar,
        raising=True,
    )


def test_auditar_fluxo_dentro_limite(monkeypatch):
    retorno = {
        "dt_ms": 250,
        "limite_dt_ms": 1000,
        "dentro_limite": True,
        "devolucao_pct": 8.0,
    }
    _patch_registrar(monkeypatch, retorno)
    auditar = importlib.import_module("agentes.zeus_carimbos_auditoria").auditar_fluxo
    resultado = auditar(100, 110, 92)
    assert resultado["registro"]["dentro_limite"] is True
    assert "dt_ms=250" in resultado["neuralese"]
    assert "devolucao_pct=8.0" in resultado["neuralese"]


def test_auditar_fluxo_fora_limite(monkeypatch):
    retorno = {
        "dt_ms": 1001,
        "limite_dt_ms": 1000,
        "dentro_limite": False,
        "devolucao_pct": 8.0,
    }
    _patch_registrar(monkeypatch, retorno)
    auditar = importlib.import_module("agentes.zeus_carimbos_auditoria").auditar_fluxo
    resultado = auditar(100, 110, 92)
    assert resultado["registro"]["dentro_limite"] is False
    assert "dt_ms=1001" in resultado["neuralese"]
    assert "dentro_limite=0" in resultado["neuralese"]

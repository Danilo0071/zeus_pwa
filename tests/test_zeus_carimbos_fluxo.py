import pytest
from agentes.zeus_carimbos_fluxo import carimbos_entrega


def test_dentro_limite_true():
    job = {"criado_ts": 1000}
    result = carimbos_entrega(job, ts=1250)
    assert result is not None
    assert result["dt_ms"] == 250
    assert result["dentro_limite"] is True


def test_dentro_limite_false():
    job = {"criado_ts": 1000}
    result = carimbos_entrega(job, ts=2500)
    assert result is not None
    assert result["dt_ms"] == 1500
    assert result["dentro_limite"] is False


def test_sem_criado_ts():
    job = {}
    result = carimbos_entrega(job, ts=2000)
    assert result is None

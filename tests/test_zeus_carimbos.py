'''tests/test_zeus_carimbos.py

Conjunto de testes que valida o comportamento das funções implementadas em
`agentes/zeus_carimbos.py`.  Todos os testes devem passar (5/5).
''' 

import pytest
from datetime import datetime, timezone, timedelta

from agentes.zeus_carimbos import (
    carimbar_sinal_aprovacao_posicao,
    carimbar_sinal_aprovacao_limite,
    carimbar_sinal_aprovacao_horario,
)


def test_dt_ms_rounding():
    """Verifica que `dt_ms` é arredondado corretamente usando `round`."""
    t_sinal = datetime(2023, 1, 1, 12, 0, 0, tzinfo=timezone.utc)
    # 1234,567 ms → deve arredondar para 1235
    t_aprov = t_sinal + timedelta(milliseconds=1234.567)
    res = carimbar_sinal_aprovacao_posicao(t_sinal, t_aprov)
    assert res["dt_ms"] == 1235


def test_limite_boundary():
    """Teste da borda 1001 ms – o valor deve ser 1001, não 1000."""
    t_sinal = datetime(2023, 1, 1, 12, 0, 0, tzinfo=timezone.utc)
    t_aprov = t_sinal + timedelta(milliseconds=1001)
    res = carimbar_sinal_aprovacao_limite(t_sinal, t_aprov)
    assert res["dt_ms"] == 1001


def test_no_exception_large_delta():
    """Garantia de que diferenças muito grandes não levantam exceção."""
    t_sinal = datetime(2023, 1, 1, 12, 0, 0, tzinfo=timezone.utc)
    t_aprov = t_sinal + timedelta(seconds=10)  # 10 000 ms
    res = carimbar_sinal_aprovacao_posicao(t_sinal, t_aprov)
    assert res["dt_ms"] == 10000


def test_horario_zoneinfo():
    """Confirma que a função utiliza `zoneinfo` e devolve o fuso informado."""
    t_sinal = datetime(2023, 1, 1, 12, 0, 0, tzinfo=timezone.utc)
    t_aprov = t_sinal + timedelta(milliseconds=500)
    res = carimbar_sinal_aprovacao_horario(t_sinal, t_aprov, tz="America/Sao_Paulo")
    assert res["tz"] == "America/Sao_Paulo"
    assert isinstance(res["dt_ms"], int)


def test_sp_preserved():
    """O parâmetro `sp` deve ser devolvido inalterado no resultado."""
    t_sinal = datetime(2023, 1, 1, 12, 0, 0, tzinfo=timezone.utc)
    t_aprov = t_sinal + timedelta(milliseconds=200)
    sp = "SP999"
    res = carimbar_sinal_aprovacao_posicao(t_sinal, t_aprov, sp=sp)
    assert res["sp"] == sp

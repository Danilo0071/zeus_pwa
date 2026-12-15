import pytest
from agentes.zeus_carimbos import carimbar_sinal, carimbar_sinal_posicao


def test_rounding_boundaries():
    # 250 ms deve arredondar para 0
    assert carimbar_sinal_posicao(250).timestamp() == 0
    # 1000 ms deve permanecer 1 segundo
    assert carimbar_sinal_posicao(1000).timestamp() == 1
    # 1001 ms deve arredondar para 1 segundo
    assert carimbar_sinal_posicao(1001).timestamp() == 1


def test_iso_keys_and_format():
    result = carimbar_sinal(1500)  # 1,5 s → arredonda para 2 s (2000 ms)
    assert set(result.keys()) == {"iso_utc", "iso_sp"}
    # Verifica que o ISO UTC corresponde ao timestamp 2
    assert result["iso_utc"].startswith("1970-01-01T00:00:02")
    # São Paulo está 3 horas atrás de UTC
    assert result["iso_sp"].startswith("1969-12-31T21:00:02")


def test_consistency_between_functions():
    dt = carimbar_sinal_posicao(1234)
    iso = carimbar_sinal(1234)["iso_utc"]
    # O ISO deve representar exatamente o mesmo instante que o datetime retornado
    assert iso == dt.isoformat()

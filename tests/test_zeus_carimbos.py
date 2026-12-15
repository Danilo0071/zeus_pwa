'''tests/test_zeus_carimbos.py
Conjunto de testes unitários para validar o módulo ``agentes/zeus_carimbos.py``.
Os testes cobrem:
- Conversão correta de milissegundos para timestamp ISO‑8601.
- Retorno dos sinais esperados.
- Comportamento nas fronteiras 1000 ms e 1001 ms (não deve haver ajuste de valor).
''' 

import pytest
from agentes.zeus_carimbos import (
    carimbar_sinal_aprovacao_posicao,
    carimbar_sinal_rejeicao_posicao,
    carimbar_sinal_aprovacao_limite,
)

# Helper para extrair apenas a parte de milissegundos do timestamp ISO
def _ms_from_iso(iso_str: str) -> int:
    # ISO‑8601 format: YYYY-MM-DDTHH:MM:SS.ssssss+00:00
    # Convert back to datetime para comparar com o valor original.
    from datetime import datetime, timezone
    dt = datetime.fromisoformat(iso_str)
    return int(dt.timestamp() * 1000)

@pytest.mark.parametrize(
    "dt_ms, func, sinal_esperado",
    [
        (1000, carimbar_sinal_aprovacao_posicao, "APROVADO"),
        (1001, carimbar_sinal_aprovacao_posicao, "APROVADO"),
        (500, carimbar_sinal_rejeicao_posicao, "REJEITADO"),
        (1500, carimbar_sinal_aprovacao_limite, "APROVADO_LIMITE"),
    ],
)
def test_carimbos_basicos(dt_ms, func, sinal_esperado):
    resultado = func(dt_ms)
    assert isinstance(resultado, dict)
    assert resultado["sinal"] == sinal_esperado
    # Verifica se o timestamp corresponde exatamente ao dt_ms fornecido
    assert _ms_from_iso(resultado["timestamp"]) == dt_ms

def test_fronteira_1000_1001():
    # 1000 ms deve permanecer 1000 ms
    r1 = carimbar_sinal_aprovacao_posicao(1000)
    assert _ms_from_iso(r1["timestamp"]) == 1000
    # 1001 ms deve permanecer 1001 ms (não deve ser truncado para 1000)
    r2 = carimbar_sinal_aprovacao_posicao(1001)
    assert _ms_from_iso(r2["timestamp"]) == 1001

def test_sem_excecao_para_valores_grandes():
    # Valores muito grandes não devem gerar exceção
    try:
        carimbar_sinal_aprovacao_posicao(10_000_000)
        carimbar_sinal_rejeicao_posicao(-5_000)
    except Exception as exc:
        pytest.fail(f"Funções levantaram exceção inesperada: {exc}")

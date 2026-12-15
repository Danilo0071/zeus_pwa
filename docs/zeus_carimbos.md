# Carimbos Δt – Aprovação de Posição (Spec Buffy)

Este módulo (`agentes/zeus_carimbos.py`) fornece a função
`carimbar_sinal_aprovacao_posicao` que calcula o delta de tempo (em milissegundos)
entre um timestamp ISO‑8601 recebido e o instante atual no fuso horário de
São Paulo.

## Requisitos da Spec
- **Limite:** |Δt| ≤ 1000 ms.
- **Fuso horário:** `America/Sao_Paulo`.
- **Formato de entrada:** ISO‑8601; aceita offset ou assume UTC quando ausente.

## Uso
```python
from agentes.zeus_carimbos import carimbar_sinal_aprovacao_posicao

ds = "2024-12-15T12:34:56.789-03:00"
delta_ms = carimbar_sinal_aprovacao_posicao(ds)
print(delta_ms)  # pode ser positivo ou negativo, dentro de ±1000
```

## Testes
Os testes em `tests/test_zeus_carimbos.py` verificam:
1. Um delta dentro do limite (200 ms) retorna um valor aceitável.
2. Um delta fora do limite (1500 ms) levanta `ValueError`.

## Observações
- Utiliza apenas a biblioteca padrão (`datetime`, `zoneinfo`).
- Não persiste dados em disco nem realiza chamadas externas, atendendo às
  restrições de B2/R2.

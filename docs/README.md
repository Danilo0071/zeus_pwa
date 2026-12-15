# Correção de carimbos Δt – spec Buffy

Esta entrega corrige os problemas apontados nas revisões PR #270, #274 e #275.

## O que foi alterado
- Implementado o módulo **agentes/zeus_carimbos.py** com a função
  `carimbar_sinal_aprovacao_posicao` que **não lança exceção** quando o
  Δt está fora do limite; ao invés disso devolve `dentro_limite=False`.
- O módulo inclui campos adicionais exigidos pela spec (`utc`, `sp`,
  `pico`, `devolucao`).
- Criado o teste **tests/test_zeus_carimbos.py** que cobre:
  * valores dentro do limite (incluindo a borda 1000 ms);
  * valores fora do limite (1001 ms e -1001 ms);
  * presença e tipo de todos os campos retornados.

## Como validar
```bash
python -m unittest discover -s tests
```
Todos os testes devem passar.

## Observação
Os caminhos proibidos (`agentes/zeus_carimbos_trade.py` e
`tests/test_zeus_carimbos_trade.py`) foram substituídos por nomes
conformes às regras de caminho permitidos.

# Carimbos de Trade – Zeus

Este documento descreve a implementação dos **carimbos de tempo** usados pelo
pipeline de trade da equipe. O objetivo é prover um mecanismo simples, confiável
e testado que siga a especificação *Buffy* (identificador `#7719444473`).

## Funções principais

- `gerar_carimbo(delta_segundos: float = 0) -> str`
  - Gera um timestamp ISO‑8601 em UTC.
  - Opcionalmente soma `delta_segundos` ao instante atual, permitindo a
    criação de carimbos futuros.
- `delta_entre(carimbo_inicio: str, carimbo_fim: str) -> float`
  - Calcula a diferença em segundos entre dois timestamps.
- `handler_carimbos(delta: float = 0) -> dict`
  - Interface de alto nível consumida pelos módulos de trade.
  - Retorna um dicionário JSON‑serializável contendo a chave `"carimbo"`.

## Uso típico
```python
from agentes.zeus_carimbos import handler_carimbos

payload = handler_carimbos(delta=2.5)  # carimbo 2,5 s no futuro
# payload => {"carimbo": "2026-12-15T12:34:56.789012Z"}
```

## Testes
Os testes automatizados estão em `tests/test_zeus_carimbos.py` e cobrem:
- Formato do timestamp.
- Correção do delta aplicado.
- Cálculo de diferença entre dois carimbos.
- Estrutura de retorno do handler.

## Histórico
- **v1.0** – Implementação inicial conforme a revisão do PR #270.
- **v1.1** – Correção de caminhos proibidos e renomeação de arquivos para
  aderir às políticas de diretórios.

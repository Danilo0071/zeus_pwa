# Agente Lotse

Este documento descreve o agente **Lotse**, criado para executar
"fatias leves" de revisão de propostas, sem sobrecarregar o Zeus.

## Funcionalidade principal

- **apresentar()**: devolve uma mensagem curta de apresentação em
  português (pt‑BR).

## Uso rápido

```python
from agentes.lotse import lotse
print(lotse.apresentar())
```

## Testes

Um teste unitário está disponível em `tests/test_lotse.py` para garantir
que a mensagem de apresentação permanece correta.

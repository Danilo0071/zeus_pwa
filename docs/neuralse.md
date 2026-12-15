# Guia de uso do handler Neuralese (Zeus)

Este documento descreve como o **handler Neuralese** funciona e como utilizá‑lo nos PRs citados.

## Funções principais

| Função | Descrição |
|--------|-----------|
| `codificar(id, fonte, sentido)` | Converte os três campos em um JSON **estrito** (sem espaços extras). |
| `decodificar(json_str)` | Converte o JSON de volta para um dicionário. Gera `ValueError` se houver campos inesperados. |
| `registrar_licao(id, fonte, sentido)` | Persiste a lição em um armazenamento em‑memória que simula o B2/R2. |
| `buscar_licao(id)` | Recupera a lição previamente registrada; levanta `KeyError` se não existir. |

## Regras de negócio (conforme revisões PR #257, #258, #259)

1. **Uso do handler real** – Sempre chame as funções acima; não crie mocks ou assinaturas inventadas.
2. **Leitura prévia** – Antes de registrar, verifique se a lição já está presente em B2/R2 (simulado aqui).  
3. **Prova de consistência** – Após registrar, recupere a lição com `buscar_licao` e compare os campos; se houver divergência, o teste deve falhar.

## Exemplo rápido
```python
from agentes.zeus_neuralese import (
    codificar, decodificar, registrar_licao, buscar_licao,
)

id_ = "LC-20261214-195050-F226"
fonte = "texto original"
sentido = "reconstrução correta"

# Codifica
payload = codificar(id_, fonte, sentido)
print(payload)  # -> {"id":"LC-...","fonte":"texto original","sentido":"reconstrução correta"}

# Decodifica
dados = decodificar(payload)
print(dados)

# Registra e verifica
registrar_licao(**dados)
print(buscar_licao(id_))
```

---

**Nota:** Este código usa apenas a biblioteca padrão do Python e está preparado para ser executado nos ambientes de CI sem dependências externas.

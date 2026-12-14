# Registro de Lições Neuralese

Este módulo permite:

1. **Buscar** uma lição armazenada na memória B2/R2 a partir do seu ID.
2. **Registrar** a lição usando o handler real do bot (`registrar_licao_real`).

## Uso rápido

```python
from pathlib import Path
from agentes.registrar_licao_neuralese import registrar_licao_neuralese

mem_path = Path("data/memoria.json")
resultado = registrar_licao_neuralese(
    "LC-20261214-195050-F226",
    mem_path,
    fonte="B2/R2",
)

print(resultado)
# {'ok': True, 'id': '...', 'licao_id_original': 'LC-20261214-195050-F226'}
```

## Estrutura da memória

A memória deve ser um arquivo JSON no formato:

```json
{
  "LC-20261214-195050-F226": {
    "texto": "Conteúdo da lição",
    "fonte": "B2/R2"
  },
  "...": { ... }
}
```

## Testes

O diretório `tests/` contém um teste unitário que usa `pytest` e um mock
do handler real para garantir que a lógica de busca e registro funciona
independentemente de dependências externas.

# Zeus Handler

Este módulo fornece duas funções simples para persistir dados em disco usando **JSON**:

- `save_data(path: Path, data: dict)`: grava o dicionário *data* em *path* de forma segura (escreve em um arquivo temporário e o renomeia).  
- `load_data(path: Path) -> dict`: lê o conteúdo JSON de *path* e devolve o dicionário.

## Por que usar este handler?

- **Segurança**: evita arquivos corrompidos em caso de falha durante a escrita.
- **Portabilidade**: usa apenas a biblioteca padrão do Python.
- **Facilidade de teste**: o repositório inclui `tests/test_zeus_handler.py` que demonstra o ciclo completo de salvar e ler.

## Uso rápido
```python
from pathlib import Path
from agentes.zeus_handler import save_data, load_data

caminho = Path('data/estado.json')
estado = {'status': 'pronto', 'contagem': 7}

save_data(caminho, estado)
print(load_data(caminho))  # {'status': 'pronto', 'contagem': 7}
```

## Testes
Execute os testes com:
```bash
python -m unittest discover -s tests
```

O teste garante que o *round‑trip* de persistência funciona corretamente.

# Gerador de JSON

Este módulo fornece a função **gerar_resposta** que cria um objeto JSON contendo um título e um conjunto de arquivos.

## Uso
```python
from agentes.generator import gerar_resposta

payload = gerar_resposta(
    "Meu título",
    {"agentes/meu_arquivo.py": "print('Olá')"}
)
print(payload)
```

A saída é um JSON formatado com identação de 2 espaços, pronto para ser enviado a quem precisar.
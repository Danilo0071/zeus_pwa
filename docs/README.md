# Zeus – Lições Aprendidas

Este repositório contém a implementação mínima necessária para que o agente **Zeus** registre e recupere lições aprendidas durante sua operação.

## Estrutura de arquivos

- **agentes/persistencia.py** – Classe `Persistencia` que oferece `get` e `put` usando um arquivo JSON simples (`persistencia.json`).
- **agentes/zeus_licoes.py** – Funções públicas:
  - `registrar_licao(b2_get, b2_put, problema, causa_raiz, solucao_aplicada)`
  - `consultar_licoes(b2_get)`
- **tests/test_zeus_licoes.py** – Testes unitários que validam o fluxo de registro e consulta usando um mock em memória.
- **docs/README.md** – Este documento.

## Como usar

```python
from agentes.persistencia import Persistencia
from agentes.zeus_licoes import registrar_licao, consultar_licoes

# Persistência baseada em arquivo JSON
b2_get = Persistencia.get
b2_put = Persistencia.put

registrar_licao(
    b2_get=b2_get,
    b2_put=b2_put,
    problema="Exemplo de problema",
    causa_raiz="Causa raiz do exemplo",
    solucao_aplicada="Solução aplicada ao exemplo",
)

print(consultar_licoes(b2_get))
```

Execute os testes com:

```bash
python -m unittest discover -s tests
```

## Regras de desenvolvimento

- Apenas a biblioteca padrão do Python pode ser utilizada.
- Não são permitidos `eval`, `exec`, `subprocess`, `socket` ou chamadas ao sistema que alterem o ambiente.
- O arquivo `docs/README.md` está explicitamente incluído na *allowlist*.

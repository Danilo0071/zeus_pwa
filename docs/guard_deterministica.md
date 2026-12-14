# Guarda Determinística para Registro de Lições

## Por que ela existe?

Nas revisões **#257** foi identificado que alguns PRs estavam usando uma
implementação de registro que **não**:

1. Chamava o handler real (`handler_registrar_licao`).
2. Lê‑ia a lição recém‑gravada pelo mesmo **ID** para garantir que a
   persistência realmente ocorreu.
3. Verificava se o conteúdo lido coincidía com o enviado.

Sem esses passos, o teste poderia simplesmente mockar `ok=True` e um UUID
fixo, dando a impressão de sucesso mesmo que nada fosse salvo.

## Como funciona?

A função **`registrar_licao_com_guarda`** (arquivo
`agentes/zeus_guard_deterministica.py`) encapsula a lógica:

```python
resultado = handler_registrar_licao(...)
# → deve retornar {'ok': True, 'id': '<uuid>', 'fonte': 'Muse', ...}

registro = b2_baixar(resultado['id'])
assert registro['texto'] == texto
assert registro['fonte'] == fonte
```

Se qualquer das asserções falhar, a função levanta `RuntimeError`, fazendo o
teste falhar – exatamente o comportamento esperado nas revisões.

## Como testar?

O módulo de testes `tests/test_zeus_guard_deterministica.py` cobre três
cenários:

| Cenário | O que acontece | Resultado esperado |
|---------|----------------|--------------------|
| Sucesso | `b2_baixar` devolve o mesmo registro que foi enviado | `ok=True` e nenhuma exceção |
| Falha de guarda | `b2_baixar` devolve texto ou fonte diferentes | `RuntimeError` indicando falha da guarda |
| Falha do handler | O handler devolve `ok=False` | `RuntimeError` indicando falha do handler |

Os testes usam apenas a biblioteca padrão (`unittest` e `unittest.mock`).

## Integração no projeto

1. **Adicionar o arquivo** `agentes/zeus_guard_deterministica.py` ao repositório.
2. **Criar o teste** `tests/test_zeus_guard_deterministica.py`.
3. **Atualizar a documentação** (`docs/guard_deterministica.md`).
4. **Executar** `pytest -q` (ou `python -m unittest discover`) para garantir que
   todos os testes, incluindo este, passem.

Com isso, a guarda determinística estará presente e impedirá que novos PRs
repetam o erro identificado na revisão #257.

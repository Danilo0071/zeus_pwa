# Persistência da lição sintética (Item 5)

Este documento descreve o teste de integração que garante a correta persistência
de uma lição sintética conforme o requisito **item 5**.

## Objetivo

- Gravar uma lição contendo os campos `erro`, `causa`, `regra`, `ok`, `fonte` e `id`.
- Ler a lição gravada e validar que todos os campos foram preservados sem
  mistura ou alteração.

## Como executar

```bash
python -m unittest tests/test_persistencia_item5.py
```

O teste utiliza um arquivo de banco de dados temporário (`tests/_db_item5.json`) que
é criado e removido automaticamente, garantindo que a execução não afete o
ambiente de produção.

## Dependências

- Python 3.8+
- O módulo `agentes.lesson_handler` deve estar presente e exportar as funções
  `persistir_licao` e `ler_licao`.

## Notas

- Caso o handler não aceite o parâmetro `db_path`, o teste ainda funciona usando
  o storage padrão do projeto.
- Não há uso de `eval`, `exec`, `subprocess`, `socket` ou qualquer operação
  proibida.

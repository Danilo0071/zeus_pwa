# Prova da lição – Deduplicação e Busca de Resumo

Esta prova valida a correção introduzida em **agentes/zeus_licoes_fix.py**.

## Objetivo

Garantir que a função ``aplicar_registro``:

1. Atualize apenas as chaves permitidas (`resultado`, `data`, `origem`, `solucao`, `regra`).
2. Preserve valores existentes quando o registro não contém a chave.
3. Ignore valores ``None`` para evitar sobrescritas indesejadas.
4. Não introduza chaves inesperadas no estado.

## Como executar os testes

```bash
python -m unittest discover -s tests -p "test_zeus_licoes_fix.py"
```

Todos os testes devem passar sem falhas.

## Riscos mitigados

* **Perda de dados** – A implementação anterior sobrescrevia o dicionário inteiro ou truncava informações, levando a falhas em fluxos que dependem de histórico.
* **Comportamento inesperado** – Chaves não autorizadas eram inseridas, violando o contrato da API interna.
* **Falhas de deduplicação** – Ao não preservar corretamente o estado, a lógica de deduplicação falhava, gerando resultados inconsistentes.

Com esta correção, a base de código volta a ser determinística e os testes de integração que dependem de ``aplicar_registro`` devem ser aprovados.

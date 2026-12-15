# Carimbos de tempo: chaves do contrato

Esta proposta corrige as funções de carimbos de tempo em **agentes/zeus_carimbos.py** para que retornem exatamente as chaves exigidas pelo contrato:

- ``carimbar_sinal`` → ``t_sinal`` e ``t_sinal_sp``
- ``carimbar_aprovacao`` → ``t_aprovacao``, ``t_aprovacao_sp``, ``dt_ms`` e ``dentro_limite``
- ``carimbar_posicao`` → ``t_posicao``, ``t_posicao_sp``, ``pico``, ``devolucao_pct``, ``dt_ms`` e ``dentro_limite``

Os valores de data/hora são retornados em ISO‑8601 nas zonas **UTC (+00:00)** e **America/Sao_Paulo (-03:00)** usando a biblioteca padrão ``zoneinfo``. O cálculo de ``dt_ms`` e o arredondamento de ``devolucao_pct`` seguem o contrato definido nas lições aprendidas.

Os testes unitários em ``tests/test_zeus_carimbos.py`` cobrem os cinco cenários descritos:

1. Sinal em SP (‑03:00)
2. Aprovação +250 ms (dentro do limite)
3. Aprovação +1000 ms (limite máximo, ainda dentro)
4. Aprovação +1001 ms (fora do limite)
5. Cálculo de devolução percentual com pico = 100 e preço atual = 92 (resultado 8.00 %).

Execute os testes com:

```bash
python -m unittest discover -s tests
```

Todos devem passar, confirmando que o contrato está atendido.
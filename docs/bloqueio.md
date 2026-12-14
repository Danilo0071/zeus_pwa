# Bloqueio de Merge Inadequado

Este documento descreve as razões pelas quais os PRs #241, #242 e #244 foram **reprovados** e não devem ser mesclados.

## PR #241
- Implementação falsa de `registrar_licao_real` que gera UUID e retorna `ok=True` sem persistência.

## PR #242
- Handler delega corretamente, porém o teste cria um contrato inexistente, gerando falsos positivos.

## PR #244
- Apenas adiciona `docs/bloqueio.md` sem evidência reproduzível nem chamadas reais ao bot.

**Conclusão:** Nenhum desses PRs deve ser aceito até que as correções acima sejam aplicadas e validadas com testes reais.
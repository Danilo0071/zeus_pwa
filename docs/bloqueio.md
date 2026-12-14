# Bloqueio de PRs

Este documento descreve o procedimento padrão para **reprovar** um Pull Request (PR) quando:

- O diff contém apenas alterações de documentação genérica sem evidência reproduzível.
- Não há importação de módulos, comandos ou erros específicos que justifiquem a aprovação.
- Falta de chamadas ao *handler* real ou assinatura correta.

A reprovação deve ser acompanhada de um comentário que indique claramente a razão (ex.: `erro=assinatura_inventada`, `causa=handler não lido`).

> **Nota:** Este arquivo foi adicionado no PR #244 como parte da revisão de bloqueio.

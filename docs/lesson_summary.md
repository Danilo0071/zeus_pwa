# Resumo das Lições Aprendidas

## PR #244 (Reprovado)
- **Motivo:** Alteração apenas em `docs/bloqueio.md` sem evidência reproduzível.
- **Regra:** Não aprovar mudanças que não contenham código ou teste verificável.

## PR #252 (Aprovado – Merge f34efdd)
- **Alteração:** `agentes/zeus_neuralese.py` + teste.
- **Lição:** Implementar handler real com codec estrito e registrar a lição via ID.

## PR #257 (Reprovado)
- **Erro:** `memória_JSON_local` + assinatura inventada + mock_ok.
- **Causa:** Falta de leitura do handler real na `main`.
- **Regra:** Sempre usar o handler real e reler B2/R2 por ID.

## PR #258 (Reprovado → Aprovado após correção)
- **Erro inicial:** assinatura inventada + mock sem especificação.
- **Correção:** Uso do handler real com campos estruturados, sem texto livre.
- **Resultado:** PR aprovado (branch `7717160205`).

### Decisão de Registro
Para cada lição, registrar no `NeuraleseHandler` com os campos:
- `erro`
- `causa`
- `regra`
- `prova`
- `id`

Esses registros permitem auditoria e reutilização automática nas próximas revisões.

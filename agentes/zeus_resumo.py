"""Módulo de resumo de aprendizado para o agente Zeus.

Este módulo contém duas funções simples que retornam strings estáticas
representando o que foi aprendido nas últimas iterações. Não há dependências
externas além da biblioteca padrão.
"""

def resumo_auditoria() -> str:
    """Retorna um resumo curto da auditoria Neuralese implementada.

    O foco é registrar que foram criados dois arquivos novos que
    documentam a auditoria sem reescrever código existente.
    """
    return "Auditoria Neuralese: dois arquivos novos adicionados, sem modificar código pré‑existente."


def resumo_aprendizado() -> str:
    """Retorna um resumo das lições aprendidas.

    - Não sobrescrever arquivos grandes e válidos.
    - Manter o título do PR dentro do limite e evitar duplicação.
    - Limitar o tamanho dos módulos a ~60 linhas.
    """
    return "Lições: preservar arquivos existentes, respeitar limites de tamanho e títulos, criar apenas arquivos novos."

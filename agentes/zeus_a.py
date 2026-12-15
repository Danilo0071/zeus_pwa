'''Módulo Zeus A - Resumo de aprendizado sem uso de LLM.

Este módulo contém uma única função pública `resumo_aprendizado` que
retorna uma string com os principais pontos aprendidos nas missões
anteriores.
'''

def resumo_aprendizado() -> str:
    """Retorna um resumo conciso das lições aprendidas.

    - PR #299: Aprendizado aprovado, registro de evolução.
    - PR #303: Respeito ao teto de linhas e título duplicado evitado.
    - Revisão de fila: correção única, foco em testes robustos.
    """
    linhas = [
        "PR #299 aprovado – evolução registrada.",
        "PR #303 – limite de 60 linhas respeitado, título duplicado evitado.",
        "Revisão de fila – correção única, foco em testes robustos."
    ]
    return " | ".join(linhas)

'''Módulo para resumir lições aprendidas.

Função principal:
    resumo_aprendizado(licoes) -> str

Recebe uma lista de dicionários com as chaves:
    - texto: descrição da lição (str)
    - ok: indica se a lição foi provada (bool)
    - fonte: origem da prova (str)
    - id: identificador da prova (str)

Retorna um texto em português que lista as lições aprendidas e as pendentes.
Não lança exceções para itens inválidos.
''' 

def _format_item(item, learned=False):
    """Formata um item para o relatório.
    
    Args:
        item (dict): dicionário da lição.
        learned (bool): True se a lição for considerada aprendida.
    
    Returns:
        str: linha formatada.
    """
    texto = item.get('texto', 'Item inválido')
    if learned:
        fonte = item.get('fonte', '')
        lid = item.get('id', '')
        return f"- {texto} (fonte: {fonte}, id: {lid})"
    return f"- {texto} (pendente)"


def resumo_aprendizado(licoes):
    """Gera um resumo das lições aprendidas.

    Args:
        licoes (list): Lista de dicionários contendo informações da lição.

    Returns:
        str: Texto resumido em português.
    """
    if not licoes:
        return "Ainda não há lição provada."

    aprendidas = []
    pendentes = []
    for item in licoes:
        if not isinstance(item, dict):
            pendentes.append(_format_item({}, learned=False))
            continue
        ok = item.get('ok') is True
        fonte = bool(item.get('fonte'))
        lid = bool(item.get('id'))
        if ok and fonte and lid:
            aprendidas.append(_format_item(item, learned=True))
        else:
            pendentes.append(_format_item(item, learned=False))

    partes = []
    if aprendidas:
        partes.append("Lições aprendidas:\n" + "\n".join(aprendidas))
    if pendentes:
        partes.append("Lições pendentes:\n" + "\n".join(pendentes))
    return "\n\n".join(partes)

'''Módulo de resposta rápida.

Fornece uma função simples que devolve uma mensagem de confirmação
para a entrada recebida.
'''

def resposta_rapida(mensagem: str) -> str:
    """Retorna uma resposta curta indicando que a mensagem foi recebida.

    Exemplo:
        >>> resposta_rapida("olá")
        'Recebido: olá'
    """
    return f"Recebido: {mensagem}"

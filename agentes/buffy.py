'''
Módulo Buffy: aplica patch tardio em um pedido.
'''

def aplicar_patch_tardio(pedido: dict) -> dict:
    """
    Marca o pedido como tendo recebido patch tardio.

    Args:
        pedido: dicionário contendo ao menos a chave 'id'.

    Returns:
        O mesmo dicionário com a chave 'patch_tardio' = True.
    """
    if not isinstance(pedido, dict):
        raise TypeError("pedido deve ser um dict")
    pedido = pedido.copy()
    pedido["patch_tardio"] = True
    return pedido

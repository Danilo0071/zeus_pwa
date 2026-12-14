from .registrar_licao_persistencia import registrar_licao_real
from .storage import obter_licao

def handler_registrar_licao(texto, fonte):
    """Handler exposto ao bot. Delegação direta à implementação real."""
    return registrar_licao_real(texto, fonte)

def formatar_prova(resultado):
    """Formata a prova (resultado) para exibição ao usuário.

    Args:
        resultado (dict): Dicionário retornado por ``handler_registrar_licao``.
    """
    if not resultado.get("ok"):
        return "Falha ao registrar lição."
    return f"Lição registrada com ID {resultado['id']} (fonte: {resultado['fonte']})."

def buscar_licao_por_id(lid):
    """Recupera a lição persistida pelo ID.

    Levanta ``KeyError`` caso o ID não exista.
    """
    licao = obter_licao(lid)
    if licao is None:
        raise KeyError(f"Lição com ID {lid} não encontrada.")
    return licao

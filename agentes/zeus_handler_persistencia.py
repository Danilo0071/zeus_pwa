'''Handler que delega ao registrar_licao_real e formata a prova.'''

from typing import Dict
from .registrar_licao_real import registrar_licao_real

def handler_registrar_licao(texto: str, fonte: str) -> Dict[str, object]:
    """Chama a função real de registro e devolve o resultado."""
    return registrar_licao_real(texto, fonte)

def formatar_prova(resultado: Dict[str, object]) -> str:
    """Formata o dicionário de prova para exibição."""
    if not resultado.get("ok"):
        return "Falha ao registrar a lição."
    return (
        f"Lição registrada com sucesso!\n"
        f"ID: {resultado.get('id')}\n"
        f"Fonte: {resultado.get('fonte')}\n"
        f"Texto: {resultado.get('texto')}"
    )

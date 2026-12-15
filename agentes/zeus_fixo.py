# agentes/zeus_fixo.py
"""
Módulo Zeus Fixo - Implementa funções auxiliares para o agente Zeus.
"""

def aplicar_registro(registro: dict, resultado: dict) -> dict:
    """Atualiza o dicionário ``resultado`` com os campos relevantes de ``registro``.

    O ``registro`` deve ser um mapeamento que pode conter as chaves
    ``'data'``, ``'origem'``, ``'solucao'`` e ``'regra'``.  Cada chave presente
    é copiada para ``resultado``; chaves desconhecidas são ignoradas.

    Args:
        registro: Dicionário contendo os dados a serem aplicados.
        resultado: Dicionário que será atualizado in‑place.

    Returns:
        O próprio dicionário ``resultado`` atualizado.
    """
    for chave in ("data", "origem", "solucao", "regra"):
        if chave in registro:
            resultado[chave] = registro[chave]
    return resultado

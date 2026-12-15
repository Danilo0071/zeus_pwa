# -*- coding: utf-8 -*-
"""Módulo responsável por avaliar encolhimento de cerca."""

from typing import Dict


def avaliar_encolhimento(atual: int, novo: int, delecoes: int) -> Dict[str, object]:
    """
    Avalia se a mudança de cerca deve ser aceita.

    Retorna um dicionário com:
        - ok (bool): True se a mudança é aceita.
        - erro_codigo (str): Código de erro quando ok é False.
        - piso (int): Valor atual (piso).
        - teto (int): Valor novo (teto).
    """
    # valores de retorno padrão
    resultado = {
        "ok": True,
        "erro_codigo": "",
        "piso": atual,
        "teto": novo,
    }

    # regra de fail‑closed: só rejeita quando a cerca já está grande
    # (atual >= 100) e a redução ultrapassa 20% ou as deleções excedem
    # o maior entre 50 e 15% do valor atual.
    limite_delecoes = max(50, int(0.15 * atual))
    reducao_excessiva = novo < 0.8 * atual

    if atual >= 100 and (reducao_excessiva or delecoes > limite_delecoes):
        resultado["ok"] = False
        resultado["erro_codigo"] = "encolhimento"

    return resultado

# ----------------------------------------------------------------------
# Funções auxiliares (não usadas nos testes atuais, mas mantidas para
# compatibilidade com versões anteriores do módulo).

def _calcula_limite_delecoes(atual: int) -> int:
    """Calcula o limite de deleções permitido."""
    return max(50, int(0.15 * atual))

def _reducao_excessiva(atual: int, novo: int) -> bool:
    """Indica se a redução ultrapassa 20% do valor atual."""
    return novo < 0.8 * atual

# ----------------------------------------------------------------------
# End of module

# vim: set ft=python ts=4 sw=4 et:

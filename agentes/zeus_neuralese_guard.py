# agentes/zeus_neuralese_guard.py
"""Guard para garantir uso correto do handler Neuralese."""

from __future__ import annotations

from typing import Any

# Importa o handler real
from .zeus_neuralese import (
    registrar_licao_neuralese,
    buscar_licao_neuralese,
    codificar,
    decodificar,
)

def registrar_e_verificar(id_licao: str, conteudo: str) -> bool:
    """
    Registra a lição usando o handler real e verifica se a leitura devolve
    exatamente o mesmo conteúdo.

    Retorna True em caso de sucesso, False caso contrário.
    """
    registrar_licao_neuralese(id_licao, conteudo)
    recuperado = buscar_licao_neuralese(id_licao)
    return recuperado == conteudo

def codificar_seguro(texto: str) -> str:
    """Encapsula codificar garantindo que o retorno seja string."""
    resultado = codificar(texto)
    if not isinstance(resultado, str):
        raise TypeError("codificar deve retornar uma string")
    return resultado

def decodificar_seguro(codigo: str) -> str:
    """Encapsula decodificar garantindo que o retorno seja string."""
    resultado = decodificar(codigo)
    if not isinstance(resultado, str):
        raise TypeError("decodificar deve retornar uma string")
    return resultado

def validar_handler() -> dict[str, Any]:
    """
    Retorna um dicionário indicando a presença das funções esperadas no
    módulo principal. Utilizado nos testes para garantir que nenhuma
    função foi removida inadvertidamente.
    """
    from . import zeus_neuralese as main_mod

    return {
        "codificar": callable(getattr(main_mod, "codificar", None)),
        "decodificar": callable(getattr(main_mod, "decodificar", None)),
        "registrar_licao_neuralese": callable(
            getattr(main_mod, "registrar_licao_neuralese", None)
        ),
        "buscar_licao_neuralese": callable(
            getattr(main_mod, "buscar_licao_neuralese", None)
        ),
    }

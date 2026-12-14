'''agentes/codificador.py

Implementa a codificação oficial das lições.

Contrato esperado:
    codificar_licao(erro, causa, regra, prova) -> str

O formato resultante é ``erro|causa|regra|prova`` onde os caracteres ``|`` e ``\\``
são escapados com ``\\`` (ex.: ``\|`` e ``\\``). Todos os campos são obrigatórios
e devem ser strings não‑vazias.
''' 

import re
from typing import AnyStr

_ESCAPE_MAP = {
    "\\": "\\\\",
    "|": "\\|",
}

def _escape(text: AnyStr) -> str:
    """Escapa ``\\`` e ``|`` conforme o contrato.
    """
    return text.replace('\\', _ESCAPE_MAP['\\']).replace('|', _ESCAPE_MAP['|'])

def codificar_licao(erro: str, causa: str, regra: str, prova: str) -> str:
    """Codifica os quatro campos da lição em uma única string.

    - Todos os parâmetros devem ser ``str`` não vazios.
    - ``|`` e ``\\`` são escapados.
    - O separador interno é ``|`` (pipe).
    """
    for name, value in {
        "erro": erro,
        "causa": causa,
        "regra": regra,
        "prova": prova,
    }.items():
        if not isinstance(value, str) or value == "":
            raise ValueError(f"campo '{name}' não pode ser vazio ou não‑string")

    partes = [_escape(erro), _escape(causa), _escape(regra), _escape(prova)]
    return "|".join(partes)

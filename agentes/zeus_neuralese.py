'''agentes/zeus_neuralese.py

Módulo responsável por codificar e decodificar lições no formato "Neuralese".

Formato esperado (4 campos):
    texto | prova | fonte | id

Cada campo pode conter os caracteres "|" e "\\" que são escapados como
    "\\|"  e "\\\\" respectivamente.

Regras de validação:
* Nenhum campo pode ser vazio (ValueError).
* Escape desconhecido (ex.: "\\x") gera ValueError.
* Escape final incompleto (texto termina com "\\") gera ValueError.
* O decodificador aceita exatamente 4 campos; caso contrário, levanta ValueError.
''' 

import uuid
from typing import Dict, List

_SEPARATOR = "|"
_ESCAPE_CHAR = "\\"
_ALLOWED_ESCAPES = {"|", "\\"}


def _escape(text: str) -> str:
    """Escapa ``|`` e ``\\`` em *text*.

    Primeiro escapamos a barra (``\\``) e depois o separador (``|``) para
    evitar duplo‑escape.
    """
    return text.replace(_ESCAPE_CHAR, _ESCAPE_CHAR * 2).replace(_SEPARATOR, _ESCAPE_CHAR + _SEPARATOR)


def _unescape(text: str) -> str:
    """Desescapa ``|`` e ``\\``.

    Lança ``ValueError`` se encontrar sequência de escape desconhecida ou
    escape incompleto.
    """
    result: List[str] = []
    i = 0
    while i < len(text):
        ch = text[i]
        if ch == _ESCAPE_CHAR:
            i += 1
            if i >= len(text):
                raise ValueError("Escape incompleto no final da string")
            nxt = text[i]
            if nxt not in _ALLOWED_ESCAPES:
                raise ValueError(f"Escape desconhecido: \\{nxt}")
            result.append(nxt)
        else:
            result.append(ch)
        i += 1
    return "".join(result)


def _split_encoded(encoded: str) -> List[str]:
    """Divide *encoded* em campos respeitando escapes.

    Retorna lista de strings já **desescapadas**.
    """
    fields: List[str] = []
    current: List[str] = []
    i = 0
    while i < len(encoded):
        ch = encoded[i]
        if ch == _ESCAPE_CHAR:
            i += 1
            if i >= len(encoded):
                raise ValueError("Escape incompleto no final da string")
            nxt = encoded[i]
            if nxt not in _ALLOWED_ESCAPES:
                raise ValueError(f"Escape desconhecido: \\{nxt}")
            current.append(nxt)
        elif ch == _SEPARATOR:
            # fim de campo
            fields.append("".join(current))
            current = []
        else:
            current.append(ch)
        i += 1
    # último campo
    fields.append("".join(current))
    return fields


def codificar_licao(texto: str, prova: str, fonte: str, id_: str) -> str:
    """Codifica quatro campos em uma única string.

    Levanta ``ValueError`` se algum campo for vazio.
    """
    for name, value in {
        "texto": texto,
        "prova": prova,
        "fonte": fonte,
        "id": id_,
    }.items():
        if not value:
            raise ValueError(f"Campo '{name}' não pode ser vazio")
    escaped = [_escape(texto), _escape(prova), _escape(fonte), _escape(id_)]
    return _SEPARATOR.join(escaped)


def decodificar_licao(codificado: str) -> Dict[str, str]:
    """Decodifica a string produzida por ``codificar_licao``.

    Retorna dicionário com as chaves ``texto``, ``prova``, ``fonte`` e ``id``.
    Levanta ``ValueError`` se o formato for inválido.
    """
    raw_fields = _split_encoded(codificado)
    if len(raw_fields) != 4:
        raise ValueError(f"Número inesperado de campos: {len(raw_fields)} (esperado 4)")
    texto, prova, fonte, id_ = raw_fields
    return {
        "texto": texto,
        "prova": prova,
        "fonte": fonte,
        "id": id_,
    }

# Funções auxiliares usadas pelos testes (não fazem I/O)

def gerar_id() -> str:
    """Gera um UUID4 como string – utilitário interno do bot."""
    return str(uuid.uuid4())

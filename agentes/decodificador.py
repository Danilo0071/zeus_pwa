'''agentes/decodificador.py

Decodifica a string produzida por ``codificar_licao``.

O decoder aceita apenas escapes ``\\|`` e ``\\\\``. Qualquer outra sequência
após ``\\`` ou um ``\\`` final sem caractere seguinte gera ``ValueError``.
''' 

from typing import Dict

def decodificar_licao(texto: str) -> Dict[str, str]:
    """Decodifica a string de lição.

    Retorna um dicionário com as chaves ``erro``, ``causa``, ``regra`` e ``prova``.
    Levanta ``ValueError`` para:
        * escape desconhecido (ex.: ``\\x``);
        * escape incompleto (texto termina em ``\\``);
        * número incorreto de campos após a divisão;
        * campo vazio após a des‑escapagem.
    """
    if not isinstance(texto, str):
        raise ValueError("texto deve ser string")

    partes = []
    buffer = []
    i = 0
    while i < len(texto):
        ch = texto[i]
        if ch == "\\":
            i += 1
            if i >= len(texto):
                raise ValueError("escape incompleto no final da string")
            esc = texto[i]
            if esc == "\\" or esc == "|":
                buffer.append(esc)
            else:
                raise ValueError(f"escape desconhecido '\\{esc}'")
        elif ch == "|":
            partes.append(''.join(buffer))
            buffer = []
        else:
            buffer.append(ch)
        i += 1
    partes.append(''.join(buffer))

    if len(partes) != 4:
        raise ValueError(f"número inesperado de campos: {len(partes)} (esperado 4)")

    nomes = ["erro", "causa", "regra", "prova"]
    resultado = {}
    for nome, valor in zip(nomes, partes):
        if valor == "":
            raise ValueError(f"campo '{nome}' não pode ser vazio após decodificação")
        resultado[nome] = valor
    return resultado

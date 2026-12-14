import re

def _escape(text: str) -> str:
    """Escapa '\' e '|' para que a codificação seja reversível."""
    return text.replace('\\', '\\\\').replace('|', '\\|')

def _unescape(text: str) -> str:
    """Reverte a operação de _escape."""
    return text.replace('\\|', '|').replace('\\\\', '\\')

def codificar_licao(erro: str, causa: str, regra: str, prova: str) -> str:
    """Codifica os quatro campos em uma única linha compacta.
    Cada campo é escapado e os campos são concatenados com '|'.
    """
    # linha única, determinística
    return f"{_escape(erro)}|{_escape(causa)}|{_escape(regra)}|{_escape(prova)}"

def decodificar_licao(texto: str) -> dict:
    """Decodifica o texto gerado por ``codificar_licao``.
    Retorna um dicionário com as chaves ``erro``, ``causa``, ``regra`` e ``prova``.
    Levanta ``ValueError`` se algum campo estiver vazio ou se o texto estiver corrompido.
    """
    # Divisão segura considerando escapes
    parts = []
    current = []
    esc = False
    for ch in texto:
        if esc:
            current.append(ch)
            esc = False
        elif ch == '\\':
            esc = True
        elif ch == '|':
            parts.append(''.join(current))
            current = []
        else:
            current.append(ch)
    parts.append(''.join(current))

    if len(parts) != 4:
        raise ValueError('Texto corrompido: número inesperado de campos')

    erro, causa, regra, prova = map(_unescape, parts)
    if not erro:
        raise ValueError('Campo "erro" vazio')
    if not causa:
        raise ValueError('Campo "causa" vazio')
    if not regra:
        raise ValueError('Campo "regra" vazio')
    if not prova:
        raise ValueError('Campo "prova" vazio')
    return {'erro': erro, 'causa': causa, 'regra': regra, 'prova': prova}

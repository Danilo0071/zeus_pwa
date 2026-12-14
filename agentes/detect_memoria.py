import re
from typing import Literal, TypedDict, Optional

class ResultadoMemoria(TypedDict, total=False):
    type: Literal["fact", "preference"]
    value: str

def detectar_memoria(frase: str) -> Optional[ResultadoMemoria]:
    """Detecta se uma frase natural representa um fato, uma preferência ou nada.

    - Fatos são identificados por verbos de ligação como "é", "são", "foi",
      "será" etc., seguidos de uma proposição completa.
    - Preferências são identificadas por palavras como "gostaria", "prefiro",
      "quero", "desejo" e retornam apenas o objeto de preferência (ex.: "café").
    - Caso a frase não corresponda a nenhum padrão, retorna ``None``.

    A função é pura: não tem efeitos colaterais e depende apenas da entrada.
    """
    frase = frase.strip()
    if not frase:
        return None

    # Padroniza a frase para minúsculas apenas para busca de palavras‑chave
    frase_lower = frase.lower()

    # Detecta preferência
    pref_match = re.search(r"\b(gostaria|prefiro|quero|desejo)\b\s+(?P<objeto>.+?)(?:\.|$)", frase_lower)
    if pref_match:
        objeto = pref_match.group('objeto').strip()
        # Remove pontuação final caso exista
        objeto = objeto.rstrip('.,;!')
        return {"type": "preference", "value": objeto}

    # Detecta fato simples (verbo de ligação seguido de complemento)
    fato_match = re.search(r"\b(é|são|foi|será|está|estão)\b\s+.+", frase_lower)
    if fato_match:
        # Retorna a frase original (preservando capitalização e pontuação)
        return {"type": "fact", "value": frase.rstrip()}

    return None

# Exemplo de uso (não executado em produção)
if __name__ == "__main__":
    exemplos = [
        "O céu é azul.",
        "Eu prefiro café.",
        "Bla bla sem sentido"
    ]
    for ex in exemplos:
        print(ex, "=>", detectar_memoria(ex))

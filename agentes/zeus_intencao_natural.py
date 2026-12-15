'''agentes/zeus_intencao_natural.py

Módulo simples para identificar a intenção de um texto em português
sem usar LLMs. Utiliza regras de palavras‑chave e devolve um dicionário
com a intenção reconhecida e um nível de confiança (0.0 a 1.0).

Exemplo de uso::

    from agentes.zeus_intencao_natural import parse_intent
    resultado = parse_intent('Quero comprar um carro')
    # {'intent': 'compra', 'confidence': 0.9}
''' 

from __future__ import annotations
import re
from typing import Dict

# Mapeamento de palavras‑chave para intenções
_KEYWORD_MAP: dict[str, str] = {
    "comprar": "compra",
    "adquirir": "compra",
    "vender": "venda",
    "trocar": "troca",
    "consultar": "consulta",
    "buscar": "consulta",
    "cancelar": "cancelamento",
}

# Expressão regular para capturar palavras isoladas (ignora acentuação)
_WORD_RE = re.compile(r"\b\w+\b", re.UNICODE)

def _normalize(text: str) -> str:
    """Normaliza a string para comparação simples.

    - Converte para minúsculas.
    - Remove acentos usando NFKD.
    - Mantém apenas caracteres alfanuméricos.
    """
    import unicodedata
    text = text.lower()
    text = unicodedata.normalize('NFKD', text)
    text = ''.join(c for c in text if not unicodedata.combining(c))
    return text

def parse_intent(text: str) -> Dict[str, object]:
    """Identifica a intenção de *text*.

    Retorna um dicionário ``{"intent": str, "confidence": float}``.
    Caso nenhuma palavra‑chave seja encontrada, a intenção será
    ``"desconhecido"`` e a confiança ``0.0``.
    """
    if not isinstance(text, str) or not text.strip():
        return {"intent": "desconhecido", "confidence": 0.0}

    normalized = _normalize(text)
    words = set(_WORD_RE.findall(normalized))

    # Busca a primeira palavra‑chave encontrada
    for kw, intent in _KEYWORD_MAP.items():
        if kw in words:
            # Confiança simples baseada no tamanho da frase
            confidence = min(1.0, max(0.3, len(words) / 10))
            return {"intent": intent, "confidence": round(confidence, 2)}

    return {"intent": "desconhecido", "confidence": 0.0}

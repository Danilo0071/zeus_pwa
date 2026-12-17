import re
import unicodedata


_REGRAS = (
    ("lembrar", r"\b(me lembra|me lembre|lembra-me|lembre-me)\b"),
    ("o_que_aprendeu", r"\b(o que (voce )?aprendeu|me mostra (suas )?licoes|mostra.*licoes)\b"),
    ("status", r"\b(status|andamento|situacao do projeto|como (esta|ta) o projeto)\b"),
    ("guardar_memoria", r"\b(anota|anote|guarda|guarde|salva|salve|registra|registre|nao esquece)\b"),
)


def detectar_intencao(texto):
    """Classifica pedidos simples em pt-BR sem LLM; nunca propaga erro."""
    if not isinstance(texto, str) or not texto.strip():
        return {"intencao": "conversa", "confianca": 0.3}
    normalizado = "".join(c for c in unicodedata.normalize("NFKD", texto.lower())
                         if not unicodedata.combining(c))
    for intencao, padrao in _REGRAS:
        if re.search(padrao, normalizado):
            return {"intencao": intencao, "confianca": 0.9}
    return {"intencao": "conversa", "confianca": 0.3}

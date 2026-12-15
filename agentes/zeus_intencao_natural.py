import unicodedata


def _normalize(text: str) -> str:
    """Remove diacritical marks and lower‑case the string."""
    nfkd = unicodedata.normalize('NFD', text)
    return ''.join([c for c in nfkd if not unicodedata.combining(c)]).lower()


def process_intent(mensagem: str) -> dict:
    """Retorna o *intent* e a *confidence* para a mensagem recebida.

    Regras de negócio (corrigidas a partir da revisão #306):
    * Normaliza acentos antes de comparar.
    * Quando a mensagem (já normalizada) contém a frase "anota ai",
      o intent é ``"anotar"`` com confiança alta (0.9).
    * Qualquer outra conversa recebe confiança fixa baixa (0.3) e
      intent ``"conversa"``.
    """
    texto_norm = _normalize(mensagem)
    if "anota ai" in texto_norm:
        return {"intent": "anotar", "confidence": 0.9}
    return {"intent": "conversa", "confidence": 0.3}

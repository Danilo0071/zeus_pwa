import re
import unicodedata

_REGRAS = (
    ("lembrar", r"\b(lembra|lembre|recorda|traz de volta|o que eu te pedi)\b"),
    ("o_que_aprendeu", r"\b(o que (voce )?aprendeu|mostra.*licoes|ensina)\b"),
    ("status", r"\b(como esta|qual (e )?o status|estado atual|situacao)\b"),
    ("guardar_memoria", r"\b(guarda isso pra mim|anota ai|nao esqueca|nao esquece|salva isso|guarda|anota|anote|salva|salve|registra|registre)\b"),
    ("conversa", r"\b(como vai|tudo bem|oi|ola)\b"),
)


def _normalize(texto):
    """Converte texto para minúsculas sem marcas diacríticas."""
    return "".join(c for c in unicodedata.normalize("NFKD", texto.lower())
                   if not unicodedata.combining(c))


def detectar_intencao(texto):
    """Detecta uma intenção pt-BR; desempata por prioridade e retorna um único rótulo."""
    base = {"intencao": "conversa", "confianca": 0.3}
    if not isinstance(texto, str) or not texto.strip():
        return {**base, "guardar_memoria": False, "lembrar": False,
                "o_que_aprendeu": False, "status": False, "conversa": True}
    normalizado = _normalize(texto)
    for intencao, padrao in _REGRAS:
        if re.search(padrao, normalizado):
            base = {"intencao": intencao, "confianca": 0.3 if intencao == "conversa" else 0.9}
            break
    return {**base, **{nome: base["intencao"] == nome for nome in
            ("guardar_memoria", "lembrar", "o_que_aprendeu", "status", "conversa")}}


def process_intent(mensagem):
    """Compatibilidade com a interface inglesa das verificações da PR #315."""
    resultado = detectar_intencao(mensagem)
    return {"intent": "anotar" if resultado["guardar_memoria"] else resultado["intencao"],
            "confidence": resultado["confianca"]}

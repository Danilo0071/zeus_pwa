import re

def _match_intent(texto: str) -> tuple[str, float]:
    """Retorna a intenção detectada e a confiança.
    Se nenhuma intenção for reconhecida, retorna ('conversa', 0.2).
    """
    if not texto or not texto.strip():
        return "conversa", 0.2

    # Normaliza o texto
    txt = texto.lower()
    # Mapas de palavras‑chave para intenções
    intent_map = {
        "guardar_memoria": [r"guarda isso pra mim", r"anota ai", r"não esqueça", r"salva isso"],
        "lembrar": [r"lembra", r"recorda", r"traz de volta", r"o que eu te pedi"],
        "o_que_aprendeu": [r"o que você aprendeu hoje", r"mostra suas lições", r"ensina", r"o que aprendeu"],
        "status": [r"como está", r"qual o status", r"estado atual", r"situacao"],
        "conversa": [r"como vai", r"tudo bem", r"oi", r"olá"]
    }

    for intent, patterns in intent_map.items():
        for pat in patterns:
            if re.search(pat, txt):
                # Confiança alta quando há correspondência exata
                return intent, 0.9
    # Nenhum padrão encontrado
    return "conversa", 0.3

def detectar_intencao(texto: str) -> dict:
    """Detecta a intenção de um texto em português brasileiro.

    Retorna um dicionário com as chaves:
        - intencao: nome da intenção (str)
        - confianca: grau de confiança (float entre 0 e 1)
        - guardar_memoria, lembrar, o_que_aprendeu, status, conversa:
          valores booleanos indicando se a frase se enquadra na categoria.
    """
    intent, confidence = _match_intent(texto)
    # Preenche os campos auxiliares
    result = {
        "intencao": intent,
        "confianca": confidence,
        "guardar_memoria": intent == "guardar_memoria",
        "lembrar": intent == "lembrar",
        "o_que_aprendeu": intent == "o_que_aprendeu",
        "status": intent == "status",
        "conversa": intent == "conversa",
    }
    return result

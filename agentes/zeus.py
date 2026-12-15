'''
Módulo Zeus: parser de intents limitado a cinco intents.
'''

ALLOWED_INTENTS = {"compra", "venda", "consulta", "cancelamento", "suporte"}

def parse_intent(texto: str) -> str:
    """
    Extrai a intenção a partir de um texto simples.
    Retorna a primeira intenção reconhecida ou 'desconhecida'.
    """
    if not isinstance(texto, str):
        raise TypeError("texto deve ser str")
    lowered = texto.lower()
    for intent in ALLOWED_INTENTS:
        if intent in lowered:
            return intent
    return "desconhecida"

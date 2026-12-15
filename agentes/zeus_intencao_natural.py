'''
Módulo que fornece a intenção natural do Zeus sem uso de LLM.
'''

def extrair_intencao(texto: str) -> str:
    """
    Extrai a intenção principal de um texto simples.
    A heurística usada é buscar por verbos de ação conhecidos.
    Se nenhum verbo for encontrado, retorna a própria frase em minúsculas.
    """
    verbos = {"quer", "precisa", "deseja", "preciso", "precisamos", "quero", "gostaria"}
    palavras = [p.strip('.,!?').lower() for p in texto.split()]
    for palavra in palavras:
        if palavra in verbos:
            return palavra
    return texto.lower()

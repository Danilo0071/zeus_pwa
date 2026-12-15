'''
Módulo Zeus Resumo: busca resumo de item sem falhar com dados incompletos.
'''

def buscar_resumo(item):
    """
    Recebe um item que pode ser:
    - dict com chave 'texto' contendo o conteúdo a resumir.
    - qualquer outro tipo, retornando uma string vazia.

    O resumo aqui é simplificado: retorna os primeiros 30 caracteres.
    Se o texto estiver vazio ou ausente, retorna '..'.
    """
    if isinstance(item, dict):
        texto = item.get("texto", "")
        if not isinstance(texto, str) or not texto.strip():
            return ".."
        return texto[:30] + ("..." if len(texto) > 30 else "")
    return ".."

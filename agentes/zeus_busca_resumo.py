def buscar_resumo(fontes):
    """Retorna um resumo curto citando a URL de cada fato.

    Cada item de *fontes* deve ser um dicionário com as chaves:
        - "titulo": título da fonte
        - "url": endereço da fonte (string)
        - "trecho": trecho de texto a ser resumido

    O retorno é uma string. Se *fontes* estiver vazia, retorna a mensagem
    "Sem fontes disponíveis".
    URLs duplicadas são ignoradas após a primeira ocorrência.
    """
    if not fontes:
        return "Sem fontes disponíveis"

    vistos = set()
    partes = []
    for f in fontes:
        url = f.get("url")
        if not url:
            continue  # ignora fontes sem URL
        if url in vistos:
            continue  # ignora duplicatas
        vistos.add(url)
        titulo = f.get("titulo", "")
        trecho = f.get("trecho", "")
        partes.append(f"{trecho} ({url})")

    if not partes:
        return "Sem fontes disponíveis"
    # Junta os trechos com ponto final e espaço
    return ". ".join(partes) + "."

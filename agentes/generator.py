import json


def gerar_resposta(titulo: str, arquivos: dict) -> str:
    """Retorna a string JSON contendo título e arquivos.

    Args:
        titulo: Texto do título.
        arquivos: Dicionário mapeando caminho → conteúdo.
    """
    payload = {"titulo": titulo, "arquivos": arquivos}
    return json.dumps(payload, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    # Exemplo de uso rápido
    exemplo = {
        "agentes/generator.py": "# código do gerador",
        "docs/README.md": "# Documentação do gerador"
    }
    print(gerar_resposta("Exemplo de resposta", exemplo))

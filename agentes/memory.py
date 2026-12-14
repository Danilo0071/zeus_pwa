import json
import os

MEMORY_DIR = os.path.join(os.path.dirname(__file__), "..", "memoria")
MEMORY_FILE = os.path.join(MEMORY_DIR, "B2_R2.json")

def _ensure_memory_dir():
    """Garante que o diretório de memória exista."""
    os.makedirs(MEMORY_DIR, exist_ok=True)

def salvar_licao(texto: str) -> None:
    """Salva a lição fornecida em um arquivo JSON persistente.

    Args:
        texto: O conteúdo exato da lição a ser armazenado.
    """
    _ensure_memory_dir()
    with open(MEMORY_FILE, "w", encoding="utf-8") as f:
        json.dump({"licao": texto}, f, ensure_ascii=False, indent=2)

def ler_licao() -> str:
    """Lê a lição armazenada e a devolve.

    Returns:
        O texto da lição previamente salva.

    Raises:
        FileNotFoundError: Se o arquivo de memória ainda não existir.
        KeyError: Se o JSON não contiver a chave esperada.
    """
    with open(MEMORY_FILE, "r", encoding="utf-8") as f:
        data = json.load(f)
    return data["licao"]

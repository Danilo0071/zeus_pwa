import json
from pathlib import Path
from threading import Lock
import uuid

_DATA_PATH = Path(__file__).with_name("_licoes.json")
_LOCK = Lock()

def _load():
    """Carrega o dicionário de lições a partir do arquivo JSON."""
    if _DATA_PATH.is_file():
        with _DATA_PATH.open("r", encoding="utf-8") as f:
            return json.load(f)
    return {}

def _save(data):
    """Persiste o dicionário de lições no arquivo JSON."""
    with _DATA_PATH.open("w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

def salvar_licao(texto, fonte):
    """Salva uma lição e devolve seu ID único.

    Args:
        texto (str): Conteúdo da lição.
        fonte (str): Identificador da fonte.

    Returns:
        str: UUID da lição recém‑salva.
    """
    with _LOCK:
        data = _load()
        lid = str(uuid.uuid4())
        data[lid] = {"texto": texto, "fonte": fonte}
        _save(data)
        return lid

def obter_licao(lid):
    """Recupera a lição pelo seu ID.

    Args:
        lid (str): UUID da lição.

    Returns:
        dict | None: Dicionário com ``texto`` e ``fonte`` ou ``None`` se não existir.
    """
    with _LOCK:
        data = _load()
        return data.get(lid)

import json
import pathlib
from typing import Any, Dict

# Arquivo JSON de persistência na raiz do projeto
_LESSON_FILE = pathlib.Path(__file__).parent.parent / "lesson.json"


def _load_all() -> Dict[str, Any]:
    """Carrega todas as lições do arquivo JSON.
    Se o arquivo não existir, retorna dicionário vazio.
    """
    if _LESSON_FILE.is_file():
        with _LESSON_FILE.open("r", encoding="utf-8") as f:
            return json.load(f)
    return {}


def save_lesson(lesson_id: str, content: Dict[str, Any]) -> None:
    """Salva ou atualiza a lição identificada por *lesson_id*.
    O conteúdo deve ser serializável em JSON.
    """
    data = _load_all()
    data[lesson_id] = content
    with _LESSON_FILE.open("w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def load_lesson(lesson_id: str) -> Dict[str, Any]:
    """Recupera a lição armazenada com *lesson_id*.
    Retorna dicionário vazio caso a lição não exista.
    """
    data = _load_all()
    return data.get(lesson_id, {})

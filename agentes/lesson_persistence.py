import json
import os
from typing import List, Dict, Any

# Caminho padrão onde as lições são armazenadas.  O diretório será criado se não existir.
DEFAULT_STORAGE_PATH = os.path.join(os.path.dirname(__file__), "..", "data", "lessons.json")


def _ensure_storage_path(path: str) -> str:
    """Garante que o diretório do arquivo de armazenamento exista e retorna o caminho absoluto.

    Args:
        path: caminho relativo ou absoluto para o arquivo JSON.
    Returns:
        Caminho absoluto garantido.
    """
    abs_path = os.path.abspath(path)
    directory = os.path.dirname(abs_path)
    os.makedirs(directory, exist_ok=True)
    return abs_path


def load_lessons(path: str = DEFAULT_STORAGE_PATH) -> List[Dict[str, Any]]:
    """Carrega a lista de lições a partir do arquivo JSON.

    Se o arquivo não existir, retorna uma lista vazia.
    """
    storage_file = _ensure_storage_path(path)
    if not os.path.isfile(storage_file):
        return []
    with open(storage_file, "r", encoding="utf-8") as f:
        try:
            data = json.load(f)
            if isinstance(data, list):
                return data
            # Caso o conteúdo não seja uma lista, consideramos corrompido e retornamos vazio.
            return []
        except json.JSONDecodeError:
            # Arquivo corrompido; retornamos lista vazia para evitar falhas.
            return []


def save_lesson(lesson: Dict[str, Any], path: str = DEFAULT_STORAGE_PATH) -> None:
    """Persiste uma única lição no armazenamento.

    A lição é inserida ou atualizada com base no campo ``id`` (se presente).
    Caso não exista ``id``, a lição é simplesmente acrescentada.
    """
    if not isinstance(lesson, dict):
        raise TypeError("lesson must be a dict")

    storage_file = _ensure_storage_path(path)
    lessons = load_lessons(storage_file)

    lesson_id = lesson.get("id")
    if lesson_id is not None:
        # Atualiza lição existente com o mesmo id
        for idx, existing in enumerate(lessons):
            if existing.get("id") == lesson_id:
                lessons[idx] = lesson
                break
        else:
            lessons.append(lesson)
    else:
        lessons.append(lesson)

    with open(storage_file, "w", encoding="utf-8") as f:
        json.dump(lessons, f, ensure_ascii=False, indent=2)


def get_lesson_by_id(lesson_id: Any, path: str = DEFAULT_STORAGE_PATH) -> Dict[str, Any] | None:
    """Recupera uma lição pelo seu ``id``.

    Retorna ``None`` se não encontrada.
    """
    lessons = load_lessons(path)
    for lesson in lessons:
        if lesson.get("id") == lesson_id:
            return lesson
    return None

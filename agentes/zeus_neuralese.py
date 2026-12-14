import json
from typing import Dict, Any

class NeuraleseHandler:
    """Handler simples para registrar e recuperar lições aprendidas.

    Utiliza apenas a biblioteca padrão e mantém os dados em memória.
    """

    def __init__(self) -> None:
        self._store: Dict[str, Dict[str, Any]] = {}

    def register_lesson(self, lesson_id: str, data: Dict[str, Any]) -> None:
        """Registra uma lição.

        Args:
            lesson_id: Identificador único da lição.
            data: Dicionário contendo os campos da lição (erro, causa, regra, prova, etc.).
        """
        self._store[lesson_id] = data

    def get_lesson(self, lesson_id: str) -> Dict[str, Any]:
        """Recupera a lição registrada.

        Raises:
            KeyError: Se o ``lesson_id`` não existir.
        """
        return self._store[lesson_id]

    def to_json(self) -> str:
        """Serializa todas as lições para JSON (útil para persistência externa)."""
        return json.dumps(self._store, ensure_ascii=False, indent=2)

    def load_json(self, payload: str) -> None:
        """Carrega lições a partir de um JSON.

        Substitui o conteúdo atual pelo fornecido.
        """
        self._store = json.loads(payload)

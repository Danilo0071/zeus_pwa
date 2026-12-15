from .lesson_store import save_lesson, load_lesson


def persist_shrinkage_lesson() -> str:
    """Persiste a lição curta sobre o erro de encolhimento.
    Retorna o identificador da lição salva.
    """
    lesson_id = "shrinkage_001"
    lesson = {
        "erro": "Encolhimento inesperado ao aplicar filtro",
        "causa": "Regra de limite inferior não considerada",
        "regra": "Validar limites antes de aplicar encolhimento"
    }
    save_lesson(lesson_id, lesson)
    return lesson_id


def read_shrinkage_lesson() -> dict:
    """Lê a lição persistida com o identificador padrão.
    """
    return load_lesson("shrinkage_001")

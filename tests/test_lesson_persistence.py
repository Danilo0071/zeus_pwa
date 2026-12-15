import unittest
from agentes.lesson_persistence import persist_shrinkage_lesson, read_shrinkage_lesson


class TestLessonPersistence(unittest.TestCase):
    def test_save_and_load(self):
        # Persiste a lição e verifica se o conteúdo lido corresponde ao esperado
        lesson_id = persist_shrinkage_lesson()
        self.assertEqual(lesson_id, "shrinkage_001")
        loaded = read_shrinkage_lesson()
        expected = {
            "erro": "Encolhimento inesperado ao aplicar filtro",
            "causa": "Regra de limite inferior não considerada",
            "regra": "Validar limites antes de aplicar encolhimento"
        }
        self.assertEqual(loaded, expected)


if __name__ == "__main__":
    unittest.main()

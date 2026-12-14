import unittest
from agentes.zeus_neuralese import NeuraleseHandler

class TestNeuraleseHandler(unittest.TestCase):
    def setUp(self) -> None:
        self.handler = NeuraleseHandler()
        self.sample_lesson = {
            "erro": "assinatura_inventada",
            "causa": "handler não lido",
            "regra": "usar handler real",
            "prova": "ok",
            "id": "LC-20261214-195050-F226"
        }

    def test_register_and_get(self) -> None:
        lesson_id = "LC-20261214-195050-F226"
        self.handler.register_lesson(lesson_id, self.sample_lesson)
        retrieved = self.handler.get_lesson(lesson_id)
        self.assertEqual(retrieved, self.sample_lesson)

    def test_to_json_and_load(self) -> None:
        lesson_id = "LC-20261214-195050-F226"
        self.handler.register_lesson(lesson_id, self.sample_lesson)
        json_data = self.handler.to_json()
        new_handler = NeuraleseHandler()
        new_handler.load_json(json_data)
        self.assertEqual(new_handler.get_lesson(lesson_id), self.sample_lesson)

if __name__ == "__main__":
    unittest.main()

import unittest
import os
import json
from agentes.lesson_cerca import salvar_licao_cerca, ler_licao_cerca, obter_ok_fonte_id

class TestLessonCerca(unittest.TestCase):
    def setUp(self):
        # Garante que o arquivo de lição esteja limpo antes de cada teste.
        self.path = os.path.join(os.path.dirname(__file__), "..", "agentes", "cerca_lesson.json")
        if os.path.exists(self.path):
            os.remove(self.path)

    def tearDown(self):
        # Remove o arquivo criado pelos testes para não deixar resíduos.
        if os.path.exists(self.path):
            os.remove(self.path)

    def test_salvar_e_ler(self):
        licao = {"B2": 150, "R2": 180, "fonte": "sensorX", "id": 42}
        salvar_licao_cerca(licao)
        # Verifica se o conteúdo gravado corresponde ao esperado.
        with open(self.path, "r", encoding="utf-8") as f:
            data = json.load(f)
        self.assertEqual(data, licao)
        # Verifica a leitura.
        lido = ler_licao_cerca()
        self.assertEqual(lido, licao)

    def test_obter_ok_fonte_id(self):
        licao = {"B2": 120, "R2": 190, "fonte": "src", "id": "abc"}
        esperado = {"ok": True, "fonte": "src", "id": "abc"}
        self.assertEqual(obter_ok_fonte_id(licao), esperado)

        licao2 = {"B2": 90, "R2": 210}
        esperado2 = {"ok": False, "fonte": None, "id": None}
        self.assertEqual(obter_ok_fonte_id(licao2), esperado2)

if __name__ == "__main__":
    unittest.main()

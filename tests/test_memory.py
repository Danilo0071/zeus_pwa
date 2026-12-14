import os
import json
import unittest
from agentes.memory import salvar_licao, ler_licao

class TestMemoryPersistence(unittest.TestCase):
    def setUp(self):
        # Garante ambiente limpo antes de cada teste
        self.mem_dir = os.path.join(os.path.dirname(__file__), "..", "memoria")
        os.makedirs(self.mem_dir, exist_ok=True)
        self.mem_file = os.path.join(self.mem_dir, "B2_R2.json")
        if os.path.exists(self.mem_file):
            os.remove(self.mem_file)

    def test_salvar_e_ler_licao(self):
        texto = "antes de abrir PR novo, confere se já existe PR aprovado aguardando merge; mergeia o aprovado em vez de abrir outro."
        salvar_licao(texto)
        # Verifica que o arquivo foi criado e contém o JSON esperado
        with open(self.mem_file, "r", encoding="utf-8") as f:
            data = json.load(f)
        self.assertIn("licao", data)
        self.assertEqual(data["licao"], texto)
        # Agora lê via função e compara
        lido = ler_licao()
        self.assertEqual(lido, texto)

if __name__ == "__main__":
    unittest.main()

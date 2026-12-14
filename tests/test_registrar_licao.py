import json
import uuid
import unittest
from pathlib import Path

# Importar o handler a partir do pacote agentes
from agentes.zeus_handler_persistencia import handler_registrar_licao, formatar_prova

class TestRegistrarLicaoReal(unittest.TestCase):
    def setUp(self):
        # Garantir ambiente limpo: remover arquivo de licoes se existir
        self.data_file = Path(__file__).parents[1] / "agentes" / "licoes.json"
        if self.data_file.is_file():
            self.data_file.unlink()

    def test_handler_ok(self):
        texto = "Exemplo de lição"
        fonte = "unittest"
        resultado = handler_registrar_licao(texto, fonte)

        # Verificações básicas
        self.assertTrue(resultado.get("ok"))
        self.assertEqual(resultado.get("texto"), texto)
        self.assertEqual(resultado.get("fonte"), fonte)

        # ID deve ser UUID válido
        try:
            uuid_obj = uuid.UUID(resultado.get("id"))
        except Exception as e:
            self.fail(f"ID não é UUID válido: {e}")

        # O arquivo de persistência deve conter a lição
        self.assertTrue(self.data_file.is_file())
        dados = json.loads(self.data_file.read_text(encoding="utf-8"))
        self.assertEqual(len(dados), 1)
        self.assertEqual(dados[0]["id"], resultado["id"])

    def test_formatar_prova(self):
        resultado = {"ok": True, "id": "1234", "fonte": "src", "texto": "texto"}
        saida = formatar_prova(resultado)
        self.assertIn("ID: 1234", saida)
        self.assertIn("Fonte: src", saida)
        self.assertIn("Texto: texto", saida)

if __name__ == "__main__":
    unittest.main()

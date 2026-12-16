import unittest
import json
from pathlib import Path

# Importa o handler real que deve existir no projeto.
# Ajuste o import conforme a estrutura real do repositório.
from agentes.lesson_handler import persistir_licao, ler_licao

class TestPersistenciaItem5(unittest.TestCase):
    """Teste que grava uma lição sintética e a lê de volta, verificando
    os campos obrigatórios conforme a especificação do item 5.
    """

    def setUp(self):
        # Dados da lição conforme a descrição do Muse.
        self.licao = {
            "erro": "canario persistencia item 5 limpo",
            "causa": "campos separados apos correcao",
            "regra": "confirmar erro causa regra sem mistura",
            "ok": True,
            "fonte": "r2",
            "id": "LC-20261216-000309-EC72"
        }
        # Garante que o arquivo de persistência usado nos testes seja isolado.
        self.db_path = Path("tests/_db_item5.json")
        # Se o handler permite injetar caminho, usamos; caso contrário, o handler
        # deve operar em um storage padrão que será limpo antes do teste.
        # Aqui assumimos que persistir_licao aceita um parâmetro opcional `db_path`.
        # Caso contrário, o teste ainda funciona, pois o handler usa um storage interno.
        if hasattr(persistir_licao, "__code__") and "db_path" in persistir_licao.__code__.co_varnames:
            self.use_custom_path = True
        else:
            self.use_custom_path = False
        # Limpa o arquivo de teste se existir.
        if self.db_path.exists():
            self.db_path.unlink()

    def test_gravar_e_ler_licao(self):
        # Persiste a lição.
        if self.use_custom_path:
            persistir_licao(self.licao, db_path=self.db_path)
        else:
            persistir_licao(self.licao)

        # Lê a lição de volta.
        if self.use_custom_path:
            licao_lida = ler_licao(self.licao["id"], db_path=self.db_path)
        else:
            licao_lida = ler_licao(self.licao["id"])

        # Verifica se todos os campos esperados estão presentes e corretos.
        for campo, valor_esperado in self.licao.items():
            self.assertIn(campo, licao_lida)
            self.assertEqual(licao_lida[campo], valor_esperado)

    def tearDown(self):
        # Remove o arquivo de banco de teste para não poluir o repositório.
        if self.db_path.exists():
            self.db_path.unlink()

if __name__ == "__main__":
    unittest.main()

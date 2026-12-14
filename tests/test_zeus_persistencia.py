import os
import json
import tempfile
import unittest
from datetime import datetime, timedelta

# Importa a função que será testada.
from agentes.zeus_persistencia import registrar_licao_antes_pr_novo

# Para isolar os testes, vamos redirecionar o caminho do arquivo de lições
# para um diretório temporário. O módulo ``agentes.zeus_licoes`` usa o caminho
# relativo ``memoria/licoes.json``; vamos criar esse caminho dentro do tempdir.

class TestZeusPersistencia(unittest.TestCase):
    def setUp(self):
        # Cria um diretório temporário que simula a raiz do repositório.
        self.tmpdir = tempfile.TemporaryDirectory()
        self.orig_cwd = os.getcwd()
        os.chdir(self.tmpdir.name)
        # Garante que a estrutura de pastas exista.
        os.makedirs('memoria', exist_ok=True)
        # Inicializa o arquivo de lições vazio.
        with open('memoria/licoes.json', 'w', encoding='utf-8') as f:
            json.dump([], f)

    def tearDown(self):
        os.chdir(self.orig_cwd)
        self.tmpdir.cleanup()

    def test_registra_novo_pr_quando_nao_existe(self):
        pr_id = "#300"
        retorno = registrar_licao_antes_pr_novo(pr_id)
        self.assertEqual(retorno, pr_id)
        # Verifica que a lição foi gravada.
        with open('memoria/licoes.json', 'r', encoding='utf-8') as f:
            licoes = json.load(f)
        self.assertEqual(len(licoes), 1)
        self.assertEqual(licoes[0]["pr_id"], pr_id)
        self.assertEqual(licoes[0]["status"], "aprovado_aguardando_merge")

    def test_reutiliza_pr_aprovado_existente(self):
        # Primeiro registra uma lição.
        pr_id_existente = "#310"
        registrar_licao_antes_pr_novo(pr_id_existente)
        # Agora tenta registrar outro PR; deve reutilizar o já existente.
        pr_novo = "#311"
        retorno = registrar_licao_antes_pr_novo(pr_novo)
        self.assertEqual(retorno, pr_id_existente)
        # O arquivo não deve ter crescido.
        with open('memoria/licoes.json', 'r', encoding='utf-8') as f:
            licoes = json.load(f)
        self.assertEqual(len(licoes), 1)

if __name__ == '__main__':
    unittest.main()

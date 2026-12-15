import unittest
import pathlib
import json
from agentes import zeus_planejamento

class TestZeusPlanejamento(unittest.TestCase):
    def setUp(self):
        self.md_path = pathlib.Path('docs/checklist.md')
        self.md_content = self.md_path.read_text(encoding='utf-8')

    def test_carregar_checklist(self):
        conteudo = zeus_planejamento.carregar_checklist(str(self.md_path))
        self.assertEqual(conteudo, self.md_content)

    def test_resumo_tarefas(self):
        resumo = zeus_planejamento.resumo_tarefas(self.md_content)
        # Verifica se as três seções principais foram extraídas
        self.assertCountEqual(list(resumo.keys()), ['1. Missão e Limites', '2. Medição', '3. Confiabilidade'])
        # Cada seção deve conter ao menos um item
        for itens in resumo.values():
            self.assertTrue(itens)

    def test_salvar_resumo(self):
        resumo = {'Teste': ['item']}
        destino = 'tmp_resumo.json'
        zeus_planejamento.salvar_resumo(resumo, destino)
        data = json.loads(pathlib.Path(destino).read_text(encoding='utf-8'))
        self.assertEqual(data, resumo)
        pathlib.Path(destino).unlink()

if __name__ == '__main__':
    unittest.main()

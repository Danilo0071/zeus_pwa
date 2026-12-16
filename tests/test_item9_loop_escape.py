import ast
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from agentes.zeus_agente_equipe import (
    AgenteEquipe, _normalizar_conteudo_gerado, _prioridade_lote)


class TestEscapeDuplo(unittest.TestCase):
    def test_lesson_sync_literal_vira_python_valido(self):
        bruto = '"""sync."""\\n\\ndef ok():\\n    return True\\n'
        with self.assertRaises(SyntaxError):
            ast.parse(bruto)
        corrigido = _normalizar_conteudo_gerado(
            "agentes/zeus_lesson_sync.py", bruto)
        ast.parse(corrigido)
        self.assertIn("\ndef ok():", corrigido)

    def test_codigo_valido_com_escape_intencional_intacto(self):
        valido = 'x = "a\\nb"\n'
        self.assertEqual(
            _normalizar_conteudo_gerado("agentes/x.py", valido), valido)

    def test_invalido_sem_melhora_nao_inventa(self):
        ruim = "def quebrado(:\\n"
        self.assertEqual(
            _normalizar_conteudo_gerado("agentes/x.py", ruim), ruim)

    def test_gerar_arquivos_normaliza_e_aceita_newline_crua(self):
        # LLM devolve JSON com quebra crua dentro da string e outro
        # arquivo com escape duplo: strict=False + normalizacao.
        bruto = ('{"titulo":"t","arquivos":{'
                 '"agentes/zeus_lesson_sync.py":"x = 1\\n",'
                 '"tests/test_x.py":"def test_x():\n    assert True\n"}}')
        agente = AgenteEquipe({}, lambda *a: {}, lambda prompt: bruto)
        titulo, arquivos = agente._gerar_arquivos("tarefa")
        self.assertEqual(titulo, "t")
        ast.parse(arquivos["agentes/zeus_lesson_sync.py"].decode())
        ast.parse(arquivos["tests/test_x.py"].decode())


class TestPrioridadeSonda(unittest.TestCase):
    def test_pesquisa_antes_de_tarefa_pesada(self):
        lote = [
            {"id": 3, "body": "**Toqi:** Zeus, implemente o modulo"},
            {"id": 2, "body": "Muse: Zeus, pesquise taxa selic hoje"},
            {"id": 1, "body": "**Muse:** Zeus, outra tarefa"},
        ]
        lote.sort(key=_prioridade_lote)
        self.assertEqual([c["id"] for c in lote], [2, 3, 1])


if __name__ == "__main__":
    unittest.main()

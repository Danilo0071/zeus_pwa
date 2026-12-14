import os
import json
import unittest
from agentes.zeus_pr_manager import (
    guardar_licao_antes_de_abrir_pr,
    reconhecer_chamada,
    _APPROVED_PRS,
)

class TestZeusPRManager(unittest.TestCase):
    def setUp(self):
        # limpa memória de lições
        self.licoes_path = "memoria/licoes.json"
        if os.path.exists(self.licoes_path):
            os.remove(self.licoes_path)

    def test_guardar_licao_e_merge(self):
        # PR #222 está aprovado e não mergeado
        pr_numbers = ["#222", "#211", "#218"]
        resultado = guardar_licao_antes_de_abrir_pr(
            "antes de abrir PR novo, confere se já existe PR aprovado aguardando merge",
            pr_numbers,
        )
        self.assertEqual(resultado, "#222")
        self.assertTrue(_APPROVED_PRS["#222"]["merged"])

        # verifica persistência da lição
        with open(self.licoes_path, "r", encoding="utf-8") as f:
            dados = json.load(f)
        self.assertIn(
            "antes de abrir PR novo, confere se já existe PR aprovado aguardando merge",
            dados,
        )

    def test_guardar_licao_e_novo_pr(self):
        # nenhum PR aprovado pendente
        pr_numbers = ["#211", "#218"]
        resultado = guardar_licao_antes_de_abrir_pr(
            "lição teste sem PR aprovado", pr_numbers
        )
        self.assertTrue(resultado.startswith("#new_"))
        self.assertIn(resultado, _APPROVED_PRS)
        self.assertEqual(_APPROVED_PRS[resultado]["status"], "open")

    def test_reconhecer_chamada_positiva(self):
        frases = [
            "Zeus, primeira missão: investigue",
            "muse, primeira missão: investigue",
            "Manos, primeira missão: investigue",
            "ToQi, primeira missão: investigue",
        ]
        for f in frases:
            self.assertTrue(reconhecer_chamada(f))

    def test_reconhecer_chamada_negativa(self):
        frases = [
            "Zeus primeira missão: investigue",   # falta vírgula
            "Zeus, segunda missão: investigue",  # texto diferente
            "Alice, primeira missão: investigue",# nome não permitido
            "Toqi, primeira missão: investigar", # verbo diferente
        ]
        for f in frases:
            self.assertFalse(reconhecer_chamada(f))

if __name__ == "__main__":
    unittest.main()
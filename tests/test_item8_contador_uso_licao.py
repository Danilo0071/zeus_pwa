# -*- coding: utf-8 -*-
"""Item 8: contador de uso real da licao ligado nos 2 pontos reais.

Ponto 1: retorno do registrar_licao (via _licao_neuralese) conta
registrar_ok so com ok+fonte valida+id.
Ponto 2: licao provada entrando no prompt da 2a tentativa conta
licao_consumida_no_retry so com o mesmo id.
Estado vive em storage["contador_item8"] (agente_equipe.json).
"""
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from agentes.zeus_agente_equipe import AgenteEquipe  # noqa: E402
from agentes.zeus_contador_uso_licao import ContadorUsoLicao  # noqa: E402

ID_OK = "LC-20261216-054935-2FE3"
TEXTO_LICAO = "LIC|erro>regra"


class TestContadorUnidade(unittest.TestCase):
    def test_criterio_com_procedencia_e_correlacao(self):
        c = ContadorUsoLicao()
        self.assertFalse(c.criterio_atingido())
        self.assertTrue(c.registrar_resultado(
            True, fonte="r2", licao_id=ID_OK,
            texto_licao=TEXTO_LICAO, ts=1))
        self.assertFalse(c.criterio_atingido())  # falta consumir
        self.assertTrue(c.consumir_no_retry(
            fonte="r2", licao_id=ID_OK,
            texto_licao=TEXTO_LICAO, ts=2))
        self.assertFalse(c.consumir_no_retry(
            fonte="r2", licao_id=ID_OK,
            texto_licao=TEXTO_LICAO, ts=3))
        self.assertTrue(c.criterio_atingido())

    def test_sem_procedencia_e_id_divergente_nao_contam(self):
        c = ContadorUsoLicao()
        self.assertFalse(c.registrar_resultado(True, fonte=None,
                                               licao_id=ID_OK))
        self.assertFalse(c.registrar_resultado(True, fonte="x",
                                               licao_id=ID_OK))
        self.assertFalse(c.registrar_resultado(False, fonte="r2",
                                               licao_id=ID_OK))
        self.assertEqual(c.registrar_ok, 0)
        c.registrar_resultado(True, fonte="b2", licao_id=ID_OK,
                              texto_licao=TEXTO_LICAO)
        self.assertFalse(c.consumir_no_retry(
            fonte="b2", licao_id="LC-OUTRO",
            texto_licao=TEXTO_LICAO))
        self.assertEqual(c.licao_consumida_no_retry, 0)
        self.assertFalse(c.criterio_atingido())

    def test_fonte_tambem_precisa_corresponder_ao_registro(self):
        c = ContadorUsoLicao()
        self.assertTrue(c.registrar_resultado(
            True, fonte="r2", licao_id=ID_OK,
            texto_licao=TEXTO_LICAO, ts=1))
        self.assertFalse(c.consumir_no_retry(
            fonte="b2", licao_id=ID_OK, ts=2))
        self.assertEqual(c.licao_consumida_no_retry, 0)
        self.assertFalse(c.criterio_atingido())

    def test_consumo_exige_mesmo_texto_que_foi_gravado(self):
        c = ContadorUsoLicao()
        self.assertTrue(c.registrar_resultado(
            True, fonte="r2", licao_id=ID_OK,
            texto_licao=TEXTO_LICAO, ts=1))
        self.assertFalse(c.consumir_no_retry(
            fonte="r2", licao_id=ID_OK,
            texto_licao="LIC|texto diferente", ts=2))
        self.assertEqual(c.licao_consumida_no_retry, 0)
        self.assertFalse(c.criterio_atingido())

    def test_dados_legados_contaminados_nao_satisfazem_criterio(self):
        legado = {
            "registrar_ok": 99,
            "licao_consumida_no_retry": 99,
            "registro_pendente": True,
            "ultimo_registrar": {"fonte": "r2", "id": ID_OK},
            "ultima_consumida": {"fonte": "r2", "id": ID_OK},
            "criterio_atingido": True,
        }
        c = ContadorUsoLicao(legado)
        self.assertFalse(c.criterio_atingido())
        self.assertEqual(c.registrar_ok, 0)
        self.assertEqual(c.licao_consumida_no_retry, 0)

    def test_roundtrip_storage(self):
        storage = {}
        c = ContadorUsoLicao()
        c.registrar_resultado(True, fonte="r2", licao_id=ID_OK,
                              texto_licao=TEXTO_LICAO, ts=10)
        c.consumir_no_retry(fonte="r2", licao_id=ID_OK,
                            texto_licao=TEXTO_LICAO, ts=11)
        c.gravar_no_storage(storage)
        c2 = ContadorUsoLicao.do_storage(storage)
        self.assertTrue(c2.criterio_atingido())
        self.assertEqual(storage["contador_item8"]["registrar_ok"], 1)


class _AutonomiaFake:
    def __init__(self, resultados):
        self.resultados = list(resultados)

    def propor(self, titulo, corpo, arquivos):
        return self.resultados.pop(0)


def _agente(storage, autonomia, registrar):
    prompts = []

    def llm(prompt):
        prompts.append(prompt)
        return json.dumps({"titulo": "t",
                           "arquivos": {"agentes/x.py": "# x\n"}})

    agente = AgenteEquipe(storage, lambda *a: {"id": 1}, llm,
                          autonomia=autonomia,
                          registrar_licao=registrar)
    return agente, prompts


class TestContadorLigadoNoRetry(unittest.TestCase):
    def test_retry_conta_registrar_e_consumo_mesmo_id(self):
        storage = {}
        autonomia = _AutonomiaFake([
            {"ok": False, "erro_codigo": "testes_estaticos",
             "erros": ["regra x"]},
            {"ok": True, "pr": 999, "pr_url": "u", "branch": "b"},
        ])

        def registrar(erro, causa, regra, prova):
            return {"ok": True, "fonte": "r2", "id": ID_OK,
                    "neuralese": "LIC|erro>regra"}

        agente, prompts = _agente(storage, autonomia, registrar)
        self.assertEqual(agente._tarefa("tarefa teste", "Muse", cid=1),
                         "tarefa_pr")
        contador = storage["contador_item8"]
        self.assertEqual(contador["registrar_ok"], 1)
        self.assertEqual(contador["licao_consumida_no_retry"], 1)
        self.assertTrue(contador["criterio_atingido"])
        self.assertEqual(contador["ultimo_registrar"]["id"], ID_OK)
        self.assertEqual(contador["ultima_consumida"]["id"], ID_OK)
        # a licao entrou de verdade no prompt da 2a tentativa
        self.assertIn("LIC|erro>regra", prompts[1])
        self.assertEqual(agente.status()["contador_item8"], contador)

    def test_sem_retry_nao_conta_consumo(self):
        storage = {}
        autonomia = _AutonomiaFake([
            {"ok": False, "erro_codigo": "fora_do_fluxo",
             "erros": ["fora"]},
        ])

        def registrar(erro, causa, regra, prova):
            return {"ok": True, "fonte": "r2", "id": ID_OK,
                    "neuralese": "LIC|erro>regra"}

        agente, _ = _agente(storage, autonomia, registrar)
        agente._tarefa("tarefa teste", "Muse", cid=2)
        contador = storage["contador_item8"]
        self.assertEqual(contador["registrar_ok"], 1)
        self.assertEqual(contador["licao_consumida_no_retry"], 0)
        self.assertFalse(contador["criterio_atingido"])

    def test_retry_que_nao_recebeu_resposta_llm_nao_conta_consumo(self):
        storage = {}
        autonomia = _AutonomiaFake([
            {"ok": False, "erro_codigo": "testes_estaticos",
             "erros": ["regra x"]},
        ])

        def registrar(erro, causa, regra, prova):
            return {"ok": True, "fonte": "r2", "id": ID_OK,
                    "neuralese": "LIC|erro>regra"}

        agente, _ = _agente(storage, autonomia, registrar)
        chamadas = []

        def llm(prompt):
            chamadas.append(prompt)
            if len(chamadas) == 2:
                raise RuntimeError("resposta indisponivel")
            return json.dumps({"titulo": "t",
                               "arquivos": {"agentes/x.py": "# x\\n"}})

        agente.llm = llm
        agente._tarefa("tarefa teste", "Muse", cid=4)
        self.assertEqual(len(chamadas), 2)
        self.assertIn("LIC|erro>regra", chamadas[1])
        contador = storage["contador_item8"]
        self.assertEqual(contador["registrar_ok"], 1)
        self.assertEqual(contador["licao_consumida_no_retry"], 0)
        self.assertFalse(contador["criterio_atingido"])

    def test_texto_licao_vazio_nao_prova_gravacao(self):
        storage = {}
        autonomia = _AutonomiaFake([
            {"ok": False, "erro_codigo": "fora_do_fluxo",
             "erros": ["fora"]},
        ])

        def registrar(erro, causa, regra, prova):
            return {"ok": True, "fonte": "r2", "id": ID_OK,
                    "neuralese": "  "}

        agente, _ = _agente(storage, autonomia, registrar)
        agente._tarefa("tarefa teste", "Muse", cid=5)
        contador = storage["contador_item8"]
        self.assertEqual(contador["registrar_ok"], 0)
        self.assertEqual(contador["registrar_sem_procedencia"], 1)
        self.assertFalse(contador["criterio_atingido"])

    def test_registrar_falho_nao_conta_ok(self):
        storage = {}
        autonomia = _AutonomiaFake([
            {"ok": False, "erro_codigo": "testes_estaticos",
             "erros": ["regra x"]},
            {"ok": True, "pr": 999, "pr_url": "u", "branch": "b"},
        ])

        def registrar(erro, causa, regra, prova):
            return {"ok": False, "fonte": None, "id": None,
                    "erro": "cofre fora"}

        agente, _ = _agente(storage, autonomia, registrar)
        agente._tarefa("tarefa teste", "Muse", cid=3)
        contador = storage["contador_item8"]
        self.assertEqual(contador["registrar_ok"], 0)
        self.assertEqual(contador["registrar_falha"], 1)
        self.assertEqual(contador["licao_consumida_no_retry"], 0)


if __name__ == "__main__":
    unittest.main()

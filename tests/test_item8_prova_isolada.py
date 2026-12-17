# -*- coding: utf-8 -*-
"""Teste da prova isolada do item 8 (mock/local, sem B2/R2 real)."""
import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from agentes import zeus_prova_isolada_item8 as prova  # noqa: E402

ID_OK = "LC-20261216-054935-2FE3"
CHAVE = "prova-isolada-item8/teste/contador"


class _StoreMemoria:
    def __init__(self, dados=None):
        self.dados = dict(dados or {})

    def put(self, chave, dados):
        self.dados[chave] = bytes(dados)

    def get(self, chave):
        return self.dados[chave]

    def delete(self, chave):
        self.dados.pop(chave, None)

    def exists(self, chave):
        return chave in self.dados


class TestProvaIsolada(unittest.TestCase):
    def test_ciclo_completo_e_limpeza(self):
        store = _StoreMemoria()
        res = prova.executar_prova(store, CHAVE)
        self.assertTrue(res["ok"], res)
        self.assertTrue(res["readback_registro_ok"])
        self.assertTrue(res["readback_consumo_ok"])
        self.assertTrue(res["mesmo_hash"])
        self.assertTrue(res["criterio_atingido"])
        self.assertEqual(res["fonte"], "r2")
        self.assertEqual(res["id"], ID_OK)
        self.assertTrue(res["limpo"])
        self.assertEqual(store.dados, {})

    def test_chave_da_memoria_principal_e_proibida(self):
        for chave in ("contador_item8", "agente_equipe.json",
                      "memoria/agente_equipe.json"):
            store = _StoreMemoria()
            with self.assertRaises(ValueError):
                prova.executar_prova(store, chave)
            self.assertEqual(store.dados, {})

    def test_chave_fora_do_prefixo_isolado_e_proibida(self):
        store = _StoreMemoria()
        with self.assertRaises(ValueError):
            prova.executar_prova(store, "contador_item8_copia")
        self.assertEqual(store.dados, {})

    def test_readback_adulterado_falha_e_limpa(self):
        class StoreAdulterado(_StoreMemoria):
            def get(self, chave):
                d = json.loads(super().get(chave).decode("utf-8"))
                d["registrar_ok"] = 0
                return json.dumps(d).encode("utf-8")

        store = StoreAdulterado()
        res = prova.executar_prova(store, CHAVE)
        self.assertFalse(res["ok"])
        self.assertIn("read-back", res["erro"])
        self.assertTrue(res["limpo"])
        self.assertFalse(store.exists(CHAVE))

    def test_store_local_em_disco_nao_deixa_arquivo(self):
        with tempfile.TemporaryDirectory() as d:
            store = prova.StoreLocal(d)
            res = prova.executar_prova(store, CHAVE)
            self.assertTrue(res["ok"], res)
            self.assertTrue(res["limpo"])
            self.assertEqual(os.listdir(d), [])

    def test_cli_local_imprime_json_e_sai_zero(self):
        with tempfile.TemporaryDirectory() as d:
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = prova.main(["--backend", "local",
                                 "--store-dir", d,
                                 "--chave", CHAVE])
            self.assertEqual(rc, 0)
            saida = json.loads(buf.getvalue())
            self.assertTrue(saida["ok"])
            self.assertTrue(saida["limpo"])
            self.assertEqual(os.listdir(d), [])

    def test_cli_b2_real_bloqueia_sem_inventar(self):
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = prova.main(["--backend", "b2", "--store-dir",
                             "/tmp/nao-usar"])
        self.assertEqual(rc, 2)
        saida = json.loads(buf.getvalue())
        self.assertFalse(saida["ok"])
        self.assertIn("bloqueio", saida)


if __name__ == "__main__":
    unittest.main()

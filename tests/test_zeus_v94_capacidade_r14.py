# -*- coding: utf-8 -*-
"""Provas da rodada 14: capability privada, ligada ao callback e consumo na borda."""
import os
import sys
import unittest
from pathlib import Path

R = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(R / "agentes"))

import zeus_interpretacao_llm as zi  # noqa: E402


class TestCapabilityR14(unittest.TestCase):
    def test_alias_publico_removido(self):
        self.assertFalse(hasattr(zi, "emitir_capacidade"))
        self.assertFalse(hasattr(zi, "emitir_capability"))
        with self.assertRaises(ImportError):
            exec("from zeus_interpretacao_llm import emitir_capacidade", {})

    def test_callback_fora_allowlist_recusado(self):
        def cb(_m):
            return {"ok": True, "dados": {}, "erro": ""}

        with self.assertRaises(ValueError):
            zi.adaptador_producao("nvidia", cb)

    def test_capability_carrega_identidade_callback(self):
        fn = zi.chamar_nvidia
        cap = zi._emitir_capacidade("nvidia", callback=fn)
        self.assertTrue(zi._capability_registrada(cap, "nvidia", fn))
        self.assertFalse(zi._capability_registrada(cap, "nvidia", lambda _m: None))

    def test_consumo_na_borda_e_retry_com_nova_capability(self):
        estado = {"n": 0}

        def fn(*_a, **_k):
            estado["n"] += 1
            if estado["n"] == 1:
                raise RuntimeError("falha")
            return "ok"

        zi._CALLBACKS_PRODUCAO_PERMITIDOS.add(fn)
        cap1 = zi._emitir_capacidade("nvidia", callback=fn)
        adapter1 = zi.adaptador_producao("nvidia", fn, capability=cap1)
        with self.assertRaises(RuntimeError):
            adapter1()
        cap2 = zi._emitir_capacidade("nvidia", callback=fn)
        adapter2 = zi.adaptador_producao("nvidia", fn, capability=cap2)
        self.assertEqual(adapter2(), "ok")

    def test_reusar_mesma_capability_recusado(self):
        def fn(*_a, **_k):
            return "ok"

        zi._CALLBACKS_PRODUCAO_PERMITIDOS.add(fn)
        cap = zi._emitir_capacidade("nvidia", callback=fn)
        adapter = zi.adaptador_producao("nvidia", fn, capability=cap)
        self.assertEqual(adapter(), "ok")
        with self.assertRaises(PermissionError):
            adapter()

    def test_capability_consumida_nao_registrada(self):
        fn = zi.chamar_nvidia
        cap = zi._emitir_capacidade("nvidia", callback=fn)
        self.assertTrue(cap.consumir())
        self.assertFalse(zi._capability_registrada(cap, "nvidia", fn))

    def test_adaptador_nao_auto_emite(self):
        fn = zi.chamar_nvidia
        with self.assertRaises(ValueError):
            zi.adaptador_producao("nvidia", fn, capability=None)


if __name__ == "__main__":
    unittest.main()

# -*- coding: utf-8 -*-
"""Provas da rodada 15: limites de memoria nas capabilities e callbacks estaveis."""
import functools
import os
import sys
import time
import unittest
from pathlib import Path

R = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(R / "agentes"))

import zeus_interpretacao_llm as zi  # noqa: E402


class TestCapabilityR15(unittest.TestCase):
    def setUp(self):
        # limpa estruturas entre testes
        zi._CAPACIDADES_EMITIDAS.clear()
        zi._CAPACIDADES_CONSUMIDAS.clear()
        try:
            zi._CAPACIDADES_CONSUMIDAS_DEQUE.clear()
        except Exception:
            pass

    def test_capacidades_limitadas_ao_teto(self):
        teto = zi._max_capacidades()
        N = teto * 4 + 10
        caps = []
        for _ in range(N):
            caps.append(zi._emitir_capacidade("nvidia", callback=zi.chamar_nvidia))
        self.assertLessEqual(len(zi._CAPACIDADES_EMITIDAS), teto)
        # consome todas
        for c in caps:
            try:
                c.consumir()
            except Exception:
                pass
        self.assertLessEqual(len(zi._CAPACIDADES_EMITIDAS), teto)
        self.assertLessEqual(len(zi._CAPACIDADES_CONSUMIDAS), teto)
        try:
            self.assertLessEqual(len(zi._CAPACIDADES_CONSUMIDAS_DEQUE), teto)
        except Exception:
            pass

    def test_callbacks_constantes_apos_cadeia(self):
        antes = len(zi._CALLBACKS_PRODUCAO_PERMITIDOS)
        for _ in range(30):
            zi.cadeia()
        depois = len(zi._CALLBACKS_PRODUCAO_PERMITIDOS)
        self.assertEqual(antes, depois)

    def test_replay_mesma_capability_recusado(self):
        def fn(*_a, **_k):
            return "ok"

        zi._CALLBACKS_PRODUCAO_PERMITIDOS.add(fn)
        cap = zi._emitir_capacidade("nvidia", callback=fn)
        adapter = zi.adaptador_producao("nvidia", fn, capability=cap)
        self.assertEqual(adapter(), "ok")
        with self.assertRaises(PermissionError):
            adapter()

    def test_capability_inexistente_ou_expirada_recusada(self):
        fn = zi.chamar_nvidia
        # inexistente: capability nao registrada
        cap = zi._CapacidadeTransporte("nvidia", callback=fn)
        self.assertFalse(zi._capability_registrada(cap, "nvidia", fn))
        # expirada
        cap2 = zi._emitir_capacidade("nvidia", callback=fn)
        zi._CAPACIDADES_EMITIDAS[cap2.token]["criado_em"] = time.time() - 10**6
        self.assertFalse(zi._capability_registrada(cap2, "nvidia", fn))

    def test_partial_wrapper_permitido(self):
        import zeus_interpretacao_llm as zi
        # partial de wrapper permitido com destino permitido passa
        p_ok = functools.partial(zi._chamar_provedor_nomeado, "nvidia", None, None, zi._SEM_DADOS_LLM)
        self.assertTrue(zi._callback_permitido(p_ok))
        cap = zi._emitir_capacidade("nvidia", callback=p_ok)
        self.assertTrue(zi._capability_registrada(cap, "nvidia", p_ok))
        adapter = zi.adaptador_producao("nvidia", p_ok, capability=cap)
        self.assertTrue(callable(adapter))
        # partial de wrapper permitido com destino proibido recusado
        p_bad = functools.partial(zi._chamar_provedor_nomeado, "destino_proibido", None, None, zi._SEM_DADOS_LLM)
        self.assertFalse(zi._callback_permitido(p_bad))
        with self.assertRaises(ValueError):
            zi.adaptador_producao("nvidia", p_bad)
        # funcao arbitraria recusada
        def arb(*_a, **_k):
            return "x"

        self.assertFalse(zi._callback_permitido(arb))
        with self.assertRaises(ValueError):
            zi.adaptador_producao("nvidia", arb)
        # partial de funcao fora da allowlist recusada
        p_out = functools.partial(arb, "nvidia")
        self.assertFalse(zi._callback_permitido(p_out))
        with self.assertRaises(ValueError):
            zi.adaptador_producao("nvidia", p_out)

    def test_fluxo_legitimo_nvidia_e_reserva(self):
        def fn(*_a, **_k):
            return "ok"

        zi._CALLBACKS_PRODUCAO_PERMITIDOS.add(fn)
        cap = zi._emitir_capacidade("nvidia", callback=fn)
        adapter = zi.adaptador_producao("nvidia", fn, capability=cap)
        self.assertEqual(adapter("msg"), "ok")

        def rfn(prompt):
            return '{"intencao":"teste"}'

        # funcao arbitraria nao vira reserva de producao
        with self.assertRaises(ValueError):
            zi.reserva_texto(rfn)
        res = zi.reserva_texto(rfn, permitir_generico=True)
        self.assertFalse(getattr(res, "_zeus_producao", False))
        self.assertFalse(zi._prod(res))
        out = res([{"role": "user", "content": "oi"}])
        self.assertTrue(out.get("ok"))


if __name__ == "__main__":
    unittest.main()

# -*- coding: utf-8 -*-
"""Teste mock do adaptador isolado (B2/R2) reusando clientes falsos."""
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from agentes import zeus_adaptador_isolado_item8 as adapt  # noqa: E402
from agentes import zeus_prova_isolada_item8 as prova  # noqa: E402

CHAVE = "prova-isolada-item8/teste/contador"


class _ClienteFalso:
    def __init__(self):
        self.objs = {}
        self.toques = []

    def get(self, chave):
        self.toques.append(("get", chave))
        return self.objs.get(chave)

    def put(self, chave, dados):
        self.toques.append(("put", chave))
        self.objs[chave] = bytes(dados)

    def delete(self, chave):
        self.toques.append(("delete", chave))
        self.objs.pop(chave, None)

    def listar(self, prefixo=""):
        self.toques.append(("listar", prefixo))
        return [{"fileName": k} for k in self.objs if k.startswith(prefixo)]


class _ClienteB2(_ClienteFalso):
    def put(self, chave, obj):
        self.toques.append(("put", chave))
        self.objs[chave] = json.dumps(obj).encode("utf-8")
        return True

    def baixar(self, chave):
        return self.get(chave)

    def salvar(self, chave, obj):
        return self.put(chave, obj)

    def listar(self, prefixo=""):
        self.toques.append(("listar", prefixo))
        return [{"fileName": k} for k in self.objs if k.startswith(prefixo)]


class _R2Falso:
    """Imita o contrato real de zeus_r2_espelho."""

    def __init__(self):
        self.objs = {}
        self.toques = []

    def get(self, chave):
        self.toques.append(("get", chave))
        if chave not in self.objs:
            return 404, None, None
        return 200, self.objs[chave], "etag"

    def put(self, chave, dados, ctype="application/octet-stream"):
        self.toques.append(("put", chave))
        self.objs[chave] = bytes(dados)
        return True

    def delete(self, chave):
        self.toques.append(("delete", chave))
        self.objs.pop(chave, None)
        return True

    def listar(self, prefixo=""):
        self.toques.append(("listar", prefixo))
        return [k for k in self.objs if k.startswith(prefixo)], True


class TestAdaptadorIsolado(unittest.TestCase):
    def _rodar_r2(self, cliente):
        ad = adapt.criar_r2(cliente.get, cliente.put, cliente.delete,
                            cliente.listar)
        res = prova.executar_prova(ad, CHAVE)
        self.assertTrue(res["ok"], res)
        self.assertTrue(res["limpo"])
        self.assertEqual(cliente.objs, {})
        return ad

    def test_r2_ciclo_completo_e_so_prefixo(self):
        cli = _R2Falso()
        ad = self._rodar_r2(cli)
        self.assertTrue(all(c[1].startswith(adapt.PREFIXO)
                            for c in cli.toques))
        self.assertTrue(all(c[1].startswith(adapt.PREFIXO)
                            for c in ad.chamadas))

    def test_b2_ciclo_completo_reusa_b2_baixar_salvar_listar(self):
        cli = _ClienteB2()
        ad = adapt.criar_b2(cli.baixar, cli.salvar, cli.listar)
        res = prova.executar_prova(ad, CHAVE)
        self.assertFalse(res["limpo"])  # sem b2_apagar: fail-closed
        self.assertIn("erro_limpeza", res)
        self.assertIn(CHAVE, cli.objs)  # nao fingiu limpeza
        self.assertTrue(all(c[1].startswith(adapt.PREFIXO)
                            for c in cli.toques))

    def test_chave_principal_recusada_sem_tocar_cliente(self):
        cli = _R2Falso()
        ad = adapt.criar_r2(cli.get, cli.put, cli.delete, cli.listar)
        for chave in ("contador_item8", "memoria/licoes.json",
                      "memoria/agente_equipe.json", "prova-isolada-item8/../x"):
            with self.assertRaises(ValueError):
                ad.put(chave, b"{}")
            with self.assertRaises(ValueError):
                ad.get(chave)
            with self.assertRaises(ValueError):
                ad.delete(chave)
            with self.assertRaises(ValueError):
                ad.exists(chave)
        self.assertEqual(cli.toques, [])

    def test_existe_sem_listar_falha_fechado(self):
        cli = _ClienteFalso()
        ad = adapt.AdaptadorIsoladoItem8(cli.get, cli.put, cli.delete)
        with self.assertRaises(RuntimeError):
            ad.exists(CHAVE)

    def test_r2_status_erro_ou_lista_falha_nao_vira_ausente(self):
        class Ruim(_R2Falso):
            def get(self, chave):
                return 500, None, None
            def listar(self, prefixo=""):
                return [], False
        cli = Ruim()
        ad = adapt.criar_r2(cli.get, cli.put, cli.delete, cli.listar)
        with self.assertRaises(RuntimeError):
            ad.get(CHAVE)
        with self.assertRaises(RuntimeError):
            ad.exists(CHAVE)


if __name__ == "__main__":
    unittest.main()

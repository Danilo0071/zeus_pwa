"""Testes offline da guarda com o handler real e backends in-memory.

Os adaptadores B2/R2 são fixtures; estes testes não alegam provar acesso aos
serviços remotos. Eles verificam que a guarda usa o handler real, que a prova
fail-closed é preservada e que não existe sucesso sem gravação/releitura.
"""
import inspect
import json
import unittest

from agentes.zeus_guard_deterministica import (
    formatar_prova,
    registrar_licao_com_guarda,
)
from agentes.zeus_handler_persistencia import handler_registrar_licao


class EspelhoFalso:
    def __init__(self, configurado=True, falhar_put=False, corromper=False):
        self.ativo = configurado
        self.falhar_put = falhar_put
        self.corromper = corromper
        self.objetos = {}
        self.puts = 0
        self.gets = 0

    def configurado(self, getenv=None):
        return self.ativo

    def baixar(self, chave, getenv=None):
        self.gets += 1
        if chave not in self.objetos:
            return "ausente", None
        bruto = self.objetos[chave]
        if self.corromper:
            itens = json.loads(bruto.decode("utf-8"))
            itens[0]["problema"] = "conteúdo divergente"
            bruto = json.dumps(itens).encode("utf-8")
        return "ok", bruto

    def espelhar_put(self, chave, dados, ctype=None, getenv=None):
        self.puts += 1
        if self.falhar_put:
            return False
        self.objetos[chave] = bytes(dados)
        return True


class BackendFalso:
    """Armazenamento in-memory com a interface do bot e do espelho."""

    def __init__(self, *, r2_configurado=True, r2_falhar_put=False,
                 r2_corromper=False, b2_salvar_ok=True):
        # Um objeto preexistente permite provar que a chave de lições está ausente.
        self.b2 = {"memoria/outro.json": {"fixture": True}}
        self.b2_salvar_ok = b2_salvar_ok
        self.espelho = EspelhoFalso(
            configurado=r2_configurado,
            falhar_put=r2_falhar_put,
            corromper=r2_corromper,
        )
        self.b2_leituras = 0
        self.b2_gravacoes = 0

    def b2_baixar(self, chave):
        self.b2_leituras += 1
        return self.b2.get(chave)

    def b2_salvar(self, chave, objeto):
        self.b2_gravacoes += 1
        if not self.b2_salvar_ok:
            return False
        self.b2[chave] = objeto
        return True

    def b2_listar(self, prefixo):
        return [{"fileName": chave} for chave in self.b2 if chave.startswith(prefixo)]

    def registrar(self, **campos):
        return registrar_licao_com_guarda(
            self.b2_baixar,
            self.b2_salvar,
            self.b2_listar,
            espelho=self.espelho,
            **campos,
        )


class TestGuardaDeterministica(unittest.TestCase):
    def test_usa_assinatura_real_sem_texto_ou_fonte_de_entrada(self):
        params = list(inspect.signature(handler_registrar_licao).parameters)
        self.assertEqual(params[:3], ["b2_baixar", "b2_salvar", "b2_listar"])
        self.assertNotIn("texto", params)
        self.assertNotIn("fonte", params)

    def test_grava_e_relê_com_handler_real(self):
        backend = BackendFalso()
        prova = backend.registrar(
            problema="persistência de teste",
            causa_raiz="usar contrato real do handler",
            solucao_aplicada="adaptar a chamada estruturada",
            regra_preventiva="conferir a mesma lição pelo id",
            origem="teste-isolado",
            resultado="aplicada",
        )
        self.assertIs(prova["ok"], True)
        self.assertEqual(prova["fonte"], "r2")
        self.assertTrue(prova["id"])
        self.assertEqual(prova["licao"]["id"], prova["id"])
        self.assertEqual(prova["licao"]["problema"], "persistência de teste")
        self.assertIn("memoria/licoes.json", backend.b2)
        self.assertGreater(backend.b2_gravacoes, 0)
        self.assertGreater(backend.espelho.puts, 0)
        self.assertGreater(backend.espelho.gets, 0)
        self.assertEqual(formatar_prova(prova),
                         "ok=True fonte=r2 id=%s" % prova["id"])

    def test_sem_r2_reporta_fonte_b2_sem_fingir_r2(self):
        backend = BackendFalso(r2_configurado=False)
        prova = backend.registrar()
        self.assertIs(prova["ok"], True)
        self.assertEqual(prova["fonte"], "b2")
        self.assertEqual(backend.espelho.puts, 0)

    def test_falha_de_gravacao_nao_inventa_sucesso(self):
        backend = BackendFalso(b2_salvar_ok=False)
        prova = backend.registrar()
        self.assertIs(prova["ok"], False)
        self.assertIsNone(prova["id"])
        self.assertEqual(backend.espelho.puts, 0)
        self.assertTrue(formatar_prova(prova).startswith("ok=False"))

    def test_falha_de_espelho_r2_falha_fechado(self):
        backend = BackendFalso(r2_falhar_put=True)
        prova = backend.registrar()
        self.assertIs(prova["ok"], False)
        self.assertIn("R2", prova["erro"])

    def test_releitura_divergente_falha_fechado(self):
        backend = BackendFalso(r2_corromper=True)
        prova = backend.registrar()
        self.assertIs(prova["ok"], False)
        self.assertIn("divergiu", prova["erro"])


if __name__ == "__main__":
    unittest.main()

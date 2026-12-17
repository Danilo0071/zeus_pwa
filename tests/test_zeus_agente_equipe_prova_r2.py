"""Rota deterministica da prova isolada R2 (item 8, Buffy 17/12).

O agente Zeus nao tinha handler para rodar a prova no processo do
bot: comentario com comando caia na conversa LLM e respondia
"processo em execucao" sem executar. Esta rota roda o executor real
e comenta o JSON. Sem credencial: tudo mockado.
"""
import json
import sys
import types
import unittest

sys.path.insert(0, "agentes")
import zeus_agente_equipe as z


def _mod_fake(rc, res):
    m = types.ModuleType("agentes.zeus_prova_r2_isolada")
    m.chamadas = []

    def executar(chave):
        m.chamadas.append(chave)
        return rc, res

    m.executar = executar
    return m


class TestRotaProvaR2(unittest.TestCase):
    def _roda(self, corpo, rc=0, res=None, mod=None, autor="Buffy"):
        posts = []

        def api(metodo, caminho, payload=None):
            if isinstance(payload, dict) and "body" in payload:
                posts.append(payload["body"])
            return {"id": len(posts)}

        m = mod or _mod_fake(rc, res if res is not None else {
            "ok": True, "limpo": True, "ausencia_confirmada": True,
            "readback_registro_ok": True, "backend": "r2",
            "hash_registro": "abc123"})
        antigo = sys.modules.get("agentes.zeus_prova_r2_isolada")
        sys.modules["agentes.zeus_prova_r2_isolada"] = m
        try:
            ag = z.AgenteEquipe({}, api, lambda p: "NAO DEVERIA USAR LLM")
            r = ag.processar({"id": 9001, "body": corpo})
        finally:
            if antigo is None:
                sys.modules.pop("agentes.zeus_prova_r2_isolada", None)
            else:
                sys.modules["agentes.zeus_prova_r2_isolada"] = antigo
        return r, posts, m

    def test_buffy_dispara_e_comenta_json(self):
        corpo = ("**Buffy:** Zeus: executar prova isolada item8 agora, "
                 "chave prova-isolada-item8/real/20261217-03/contador, "
                 "sem ack.")
        r, posts, m = self._roda(corpo)
        self.assertEqual(r, "prova_r2")
        self.assertEqual(m.chamadas,
                         ["prova-isolada-item8/real/20261217-03/contador"])
        self.assertTrue(any("rc=0" in p for p in posts))
        self.assertTrue(any('"ok": true' in p for p in posts))
        self.assertTrue(all("**Zeus:**" in p for p in posts))

    def test_rc2_publica_bloqueio(self):
        corpo = ("**Buffy:** Zeus: rodar prova isolada do item 8 "
                 "prova-isolada-item8/real/x/contador")
        res = {"ok": False, "bloqueio": "R2_nao_configurado",
               "variaveis_ausentes": ["R2_ACCESS_KEY"], "segredo_lido": False}
        r, posts, _ = self._roda(corpo, rc=2, res=res)
        self.assertEqual(r, "prova_r2_nao_ok")
        self.assertTrue(any("R2_nao_configurado" in p for p in posts))
        self.assertTrue(any("rc=2" in p for p in posts))

    def test_assinatura_buffy_reconhecida(self):
        self.assertEqual(z.assinatura("**Buffy:** oi"), "Buffy")

    def test_chave_default_quando_ausente(self):
        corpo = ("**Muse:** Zeus: executar a prova R2 isolada item 8")
        r, posts, m = self._roda(corpo, autor="Muse")
        self.assertEqual(r, "prova_r2")
        self.assertTrue(m.chamadas[0].startswith("prova-isolada-item8/real/"))
        self.assertTrue(m.chamadas[0].endswith("/contador"))

    def test_modulo_ausente_nao_vira_silencio(self):
        corpo = ("**Buffy:** Zeus: executar prova isolada item8")
        posts = []

        def api(metodo, caminho, payload=None):
            if isinstance(payload, dict) and "body" in payload:
                posts.append(payload["body"])
            return {"id": len(posts)}

        bloqueio = types.ModuleType("agentes.zeus_prova_r2_isolada")

        def executar(chave):
            raise RuntimeError("modulo fora do pacote")
        bloqueio.executar = executar
        ag = z.AgenteEquipe({}, api, lambda p: "NAO USAR")
        antigo = sys.modules.get("agentes.zeus_prova_r2_isolada")
        sys.modules["agentes.zeus_prova_r2_isolada"] = bloqueio
        try:
            r = ag.processar({"id": 9002, "body": corpo})
        finally:
            if antigo is None:
                sys.modules.pop("agentes.zeus_prova_r2_isolada", None)
            else:
                sys.modules["agentes.zeus_prova_r2_isolada"] = antigo
        self.assertEqual(r, "prova_r2_erro")
        self.assertTrue(any("Prova R2 falhou" in p for p in posts))


if __name__ == "__main__":
    unittest.main()

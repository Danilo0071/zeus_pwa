# v16: timeout sem oferta duplicada; "Sim" apos oferta de
# tentar de novo repete a ultima factual do mesmo chat e nao
# cai nas propostas MIS pendentes (print 16/12 17:43).
import os
import sys
import time
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "agentes"))

from agentes import zeus_factual as fat

FRASE = "Qual o valor do ouro em Ipatinga"
TIMEOUT = ("Não conferi o valor do ouro agora. "
           "Quer que eu tente de novo?")


def _lento(consulta):
    time.sleep(2.0)
    return {"ok": False, "erro": "lento"}


class TestRetryFactual(unittest.TestCase):
    def test_timeout_ouro_sem_oferta_link_duplicada(self):
        resp = fat.responder(
            FRASE, pesquisar=_lento, formatar=lambda r: "",
            buscar_local=lambda *a: [], chat_id="v16-timeout",
            prazo_seg=0.2)
        self.assertEqual(resp, TIMEOUT)
        self.assertNotIn("Quer link", resp)
        # Guard do bot/app nao soma oferta de link/endereco.
        guard = fat.aplicar_guard(FRASE, resp, chat_id="v16-timeout")
        self.assertEqual(guard, TIMEOUT)
        self.assertEqual(guard.count("Quer"), 1)
        self.assertNotIn("endereço", guard)

    def test_sim_repete_ultima_factual_mesmo_chat(self):
        resp = fat.responder(
            FRASE, pesquisar=_lento, formatar=lambda r: "",
            buscar_local=lambda *a: [], chat_id="v16-sim",
            prazo_seg=0.2)
        self.assertEqual(resp, TIMEOUT)
        self.assertTrue(fat.tem_retry_pendente("v16-sim"))
        consultas = []

        def rapido(consulta):
            consultas.append(consulta)
            return {"ok": False, "erro": "sem itens"}

        # v20: retry repete pelo caminho direto do ouro
        import time as _t
        bid = 680.0 * fat._OURO_ONCA_G
        fat._OURO_CACHE.clear()
        fat._OURO_GET_JSON = lambda url, t: {
            "XAUBRL": {"bid": str(bid), "ask": str(bid),
                       "timestamp": str(int(_t.time()))}}
        try:
            resp2 = fat.responder(
                "Sim", pesquisar=rapido, formatar=lambda r: "",
                buscar_local=lambda *a: [{"nome": "Joalheria Teste"}],
                chat_id="v16-sim", prazo_seg=5)
        finally:
            fat._OURO_GET_JSON = None
            fat._OURO_CACHE.clear()
        self.assertIn("Ouro hoje: R$ 680,00/g", resp2)
        self.assertIn("Joalheria Teste", resp2)
        self.assertIn("sem preço conferido", resp2)
        self.assertNotIn("propostas pendentes", resp2)
        self.assertNotIn("MIS-", resp2)
        # Resolvido: oferta encerrada, proximo Sim nao repete.
        self.assertFalse(fat.tem_retry_pendente("v16-sim"))
        self.assertIsNone(fat.responder(
            "Sim", pesquisar=rapido, formatar=lambda r: "",
            chat_id="v16-sim", prazo_seg=5))

    def test_sim_outro_chat_nao_repete(self):
        fat.responder(
            FRASE, pesquisar=_lento, formatar=lambda r: "",
            buscar_local=lambda *a: [], chat_id="v16-dono",
            prazo_seg=0.2)
        # Outro chat sem oferta ativa: Sim nao e factual (segue
        # fluxo normal/proposta la).
        self.assertIsNone(fat.responder(
            "Sim", pesquisar=lambda c: {"ok": False},
            formatar=lambda r: "", chat_id="v16-outro",
            prazo_seg=5))
        self.assertTrue(fat.tem_retry_pendente("v16-dono"))

    def test_sim_sem_oferta_e_none(self):
        self.assertIsNone(fat.responder(
            "Sim", pesquisar=lambda c: {"ok": False},
            formatar=lambda r: "", chat_id="v16-nada",
            prazo_seg=5))

    def test_nao_encerra_oferta(self):
        fat.responder(
            FRASE, pesquisar=_lento, formatar=lambda r: "",
            buscar_local=lambda *a: [], chat_id="v16-nao",
            prazo_seg=0.2)
        resp = fat.responder(
            "Não", pesquisar=lambda c: {"ok": False},
            formatar=lambda r: "", chat_id="v16-nao", prazo_seg=5)
        self.assertIn("não tento", resp)
        self.assertFalse(fat.tem_retry_pendente("v16-nao"))

    def test_falha_rapida_oferta_e_sim_repete(self):
        chamadas = []

        def falha(consulta):
            chamadas.append(consulta)
            return {"ok": False, "erro": "sem itens"}

        resp = fat.responder(
            "notícias de Ipatinga hoje", pesquisar=falha,
            formatar=lambda r: "", buscar_local=lambda *a: [],
            chat_id="v16-falha", prazo_seg=5)
        if "tente de novo" in resp:
            antes = len(chamadas)
            fat.responder(
                "Sim", pesquisar=falha, formatar=lambda r: "",
                buscar_local=lambda *a: [], chat_id="v16-falha",
                prazo_seg=5)
            self.assertGreater(len(chamadas), antes)

    def test_bot_retry_antes_do_sim_nao_propostas(self):
        caminho = os.path.join(os.path.dirname(__file__), "..",
                               "bot_telegram_loop.py")
        with open(caminho, encoding="utf-8") as fh:
            fonte = fh.read()
        trecho = fonte[fonte.index("def tratar_update"):]
        i_retry = trecho.index("tem_retry_pendente")
        i_proposta = trecho.index("_tg_agentes_sim_nao(texto_lower")
        self.assertLess(i_retry, i_proposta)
        self.assertIn("eh_resposta_retry", trecho)


if __name__ == "__main__":
    unittest.main()

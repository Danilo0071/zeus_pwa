"""v99: rota rapida local fica FORA da producao (app e bot).

Regressao relatada pelo dono em 27/12: depois do merge do roteador
natural (v89), o Zeus no app ficou lento, sem fluidez, sem busca na web
e respondendo pior. Causa: a rota rapida decidia antes da LLM; fora do
catalogo virava confirmar/perguntar, e a discordancia com a LLM
bloqueava a resposta. Producao volta a: B2 -> LLM -> busca com URL ->
recusa honesta.
"""
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
import sys
sys.path.insert(0, str(RAIZ / "agentes"))


class TestProducaoSemRotaRapida(unittest.TestCase):
    def test_app_desliga_roteador_no_interpretar(self):
        src = (RAIZ / "agentes" / "zeus_app_servidor.py").read_text(
            encoding="utf-8", errors="ignore")
        trecho = src[src.index("def _interpretacao_v87"):]
        trecho = trecho[:trecho.index("def _agora_sp")]
        self.assertIn("usar_roteador=False", trecho)

    def test_bot_desliga_roteador_no_interpretar(self):
        src = (RAIZ / "agentes" / "zeus_entendimento.py").read_text(
            encoding="utf-8", errors="ignore")
        trecho = src[src.index("def _resolver_clarificacao_bot"):]
        trecho = trecho[:trecho.index("def responder(")]
        self.assertIn("usar_roteador=False", trecho)

    def test_com_roteador_desligado_llm_livre_bloqueado(self):
        # Contrato seguro (rodadas 13-15): injeção livre de callback
        # (`llm=` arbitrário) em produção é bloqueada por padrão; a main
        # antiga aceitava e chamava, o que permitia adapter arbitrário.
        # Aqui verificamos que a injeção livre NÃO é executada.
        import zeus_interpretacao_llm as zi
        chamadas = []

        def llm(_m):
            chamadas.append(1)
            return {"ok": True, "dados": {
                "intencao": "hora", "confianca": 0.95, "entidades": {},
                "ambiguidades": [], "alternativas": [],
                "texto_corrigido": "que horas sao"},
                "erro": ""}

        r = zi.interpretar("que horas sao", llm=llm, usar_roteador=False)
        self.assertFalse(r["ok"], r)
        self.assertEqual(len(chamadas), 0)
        self.assertNotEqual(r.get("fonte"), "roteador_rapido")

    def test_sem_llm_busca_web_e_alcancada(self):
        import zeus_interpretacao_llm as zi
        vistas = []

        def buscar(q):
            vistas.append(q)
            return "ouro hoje a R$ 620 o grama. FONTE: exemplo.com"

        r = zi.interpretar("quanto custa o ouro hoje",
                           provedores=[("nvidia", lambda _m: {
                               "ok": False, "dados": None,
                               "erro": "sem chave"})],
                           buscar=buscar, usar_roteador=False)
        self.assertTrue(r["ok"], r)
        self.assertEqual(r["fonte"], "busca")
        self.assertEqual(len(vistas), 1)
        self.assertIn("exemplo.com", r.get("resposta", "") + str(r.get("url")))

    def test_pergunta_aberta_tambem_vai_para_a_busca(self):
        import zeus_interpretacao_llm as zi
        self.assertTrue(zi.pedido_factual("o que houve com o bitcoin hoje"))
        self.assertTrue(zi.pedido_factual("por que o dolar subiu"))

    def test_prazo_da_cadeia_corta_provedor_lento(self):
        import time as _t
        import zeus_interpretacao_llm as zi
        chamadas = []

        def lento(_m):
            chamadas.append(1)
            _t.sleep(0.3)
            return {"ok": False, "dados": None, "erro": "timeout"}

        antigo = zi.prazo_cadeia_llm
        try:
            zi.prazo_cadeia_llm = lambda: 0.1
            r = zi.interpretar(
                "o que houve com o bitcoin hoje",
                provedores=[("a", lento), ("b", lento), ("c", lento)],
                usar_roteador=False)
        finally:
            zi.prazo_cadeia_llm = antigo
        self.assertFalse(r["ok"])
        self.assertLessEqual(len(chamadas), 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)

# v99.1: dispara CI no head final apos isolar o legado no conftest.

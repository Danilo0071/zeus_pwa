import os, sys, time, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "agentes"))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import zeus_roteador_llm as r

class TestAgentesInternos(unittest.TestCase):
    def test_especialista_por_tarefa(self):
        self.assertEqual(r.ordem_para("oi, tudo bem?")[1][0], "groq")
        self.assertEqual(r.classificar("corrija o codigo do app"), "codigo")
        self.assertEqual(r.ordem_para("corrija o codigo do app")[1][0], "nvidia")
        self.assertEqual(r.ordem_para("analise detalhada passo a passo")[1][0], "nvidia")
        self.assertEqual(r.ordem_para("descreve essa foto")[1][0], "gemini")
        self.assertEqual(r.ordem_provedores("estruturada")[:2], ["nvidia", "groq"])

    def test_heretic_sempre_ultimo(self):
        for classe in ("curta", "codigo", "midia"):
            o = r.ordem_provedores(classe, heretic_ligado=True, venice_ligado=True)
            self.assertEqual(o[-1], "heretic")
        o = r.ordem_para("usa o heretic pra responder", disponiveis=["groq", "nvidia", "gemini", "local"], heretic_ligado=True)[1]
        self.assertEqual(o[-1], "heretic")
        self.assertNotIn("heretic", r.ordem_provedores("curta"))

    def test_pedido_explicito_e_manual(self):
        self.assertEqual(r.ordem_para("usa o nemotron nisso")[1][0], "nvidia")
        self.assertEqual(r.ordem_para("oi", escolha_manual="gemini")[1][0], "gemini")
        # codigo com padrao groq aciona Nemotron sozinho
        self.assertEqual(r.ordem_para("debug no bot", escolha_manual="groq")[1][0], "nvidia")

    def test_pendurado_nao_trava(self):
        def enviar(prov, timeout, classe=None):
            if prov == "nvidia":
                time.sleep(5)
            return ("ok-" + prov, "")
        t0 = time.monotonic()
        texto, rota = r.rotear("corrija o codigo", enviar, prazo_total_s=3)
        self.assertLess(time.monotonic() - t0, 3.5)
        self.assertEqual(texto, "ok-groq")
        self.assertEqual(rota["agente"], "Groq")

    def test_conversa_fluida_groq_e_fallback(self):
        chamadas = []
        def enviar(prov, timeout, classe=None):
            chamadas.append(prov)
            return ("", "http 429 quota") if prov == "groq" else ("oi Danilo", "")
        texto, rota = r.rotear("oi", enviar, prazo_total_s=10)
        self.assertEqual(texto, "oi Danilo")
        self.assertEqual(chamadas[0], "groq")

    def test_servidor_usa_roteador(self):
        os.environ["ZEUS_HERETIC"] = "1"
        from agentes import zeus_app_servidor as srv
        vistos = []
        orig = srv._enviar_llm
        srv._enviar_llm = lambda p, m, t, temp, json_mode=False, timeout=10, classe=None: (
            vistos.append(p) or (("resposta " + p, "") if p == "groq" else ("", p + " falhou")))
        try:
            texto, nota = srv._llm_diag("oi, tudo bem?")
            self.assertEqual(texto, "resposta groq")
            vistos.clear()
            srv._enviar_llm = lambda p, m, t, temp, json_mode=False, timeout=10, classe=None: (
                vistos.append(p) or ("", p + " falhou"))
            texto, erro = srv._llm_diag("corrija o codigo do app")
            self.assertEqual(vistos[0], "nvidia")
            self.assertEqual(vistos[-1], "heretic")
        finally:
            srv._enviar_llm = orig
            os.environ.pop("ZEUS_HERETIC", None)

if __name__ == "__main__":
    unittest.main()

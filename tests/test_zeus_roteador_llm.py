import os, sys, tempfile, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "agentes"))
import zeus_roteador_llm as r
import zeus_fila_jobs as fila


class TestRoteador(unittest.TestCase):
    def test_classificacao_e_ordem(self):
        self.assertEqual(r.classificar("oi"), "curta")
        self.assertEqual(r.classificar("corrija este codigo"), "complexa")
        self.assertEqual(r.classificar("x", json_mode=True), "estruturada")
        self.assertEqual(r.ordem_provedores("curta")[0], "groq")
        self.assertEqual(r.ordem_provedores("complexa")[0], "nvidia")
        self.assertNotIn("heretic", r.ordem_provedores("curta"))
        self.assertEqual(r.ordem_provedores("curta", heretic_ligado=True)[-1],
                         "heretic")
        self.assertNotIn("venice", r.ordem_provedores("complexa"))

    def test_fallback_429_com_retry(self):
        chamadas = []
        def enviar(prov, timeout):
            chamadas.append(prov)
            return ("", "http 429 quota") if prov == "groq" else ("ok", "")
        texto, rota = r.rotear("oi", enviar)
        self.assertEqual(texto, "ok")
        self.assertEqual(chamadas, ["groq", "groq", "nvidia"])  # 1 retry

    def test_breaker_abre_e_meia_abertura(self):
        agora = [0.0]
        b = r.CircuitBreaker(limiar=3, cooldown_s=120,
                             relogio=lambda: agora[0])
        for _ in range(3):
            b.registrar("groq", False)
        self.assertFalse(b.permite("groq"))
        agora[0] = 121.0
        self.assertTrue(b.permite("groq"))
        b.registrar("groq", True)
        self.assertTrue(b.permite("groq"))

    def test_cache_e_contexto_com_teto(self):
        c = r.CacheLeve(max_itens=2, max_chars=10)
        c.guardar("a", "resposta")
        self.assertEqual(c.obter("a"), "resposta")
        c.guardar("b", "x" * 50)  # acima do teto: nao guarda
        self.assertIsNone(c.obter("b"))
        ctx = r.contexto_minimo(["x" * 1000] * 10, max_itens=5,
                                max_chars=1500)
        self.assertLessEqual(len(ctx), 1504)

    def test_skills_sob_demanda(self):
        self.assertIn("nao sou capaz", r.carregar_skill("sinceridade"))
        self.assertIn("CONFIRMAR", r.carregar_skill("autoconserto"))
        self.assertEqual(r.carregar_skill("../../etc/passwd"), "")

    def test_fila_jobs_allowlist(self):
        with tempfile.TemporaryDirectory() as tmp:
            caminho = os.path.join(tmp, "fila.jsonl")
            self.assertFalse(fila.enfileirar(caminho, "shell", "x")["ok"])
            self.assertFalse(fila.enfileirar(
                caminho, "unittest", "tests/test_trade.py")["ok"])
            self.assertTrue(fila.enfileirar(
                caminho, "py_compile", "agentes/zeus_roteador_llm.py")["ok"])
            raiz = os.path.join(os.path.dirname(__file__), "..")
            res = fila.executar_proximo(caminho, cwd=raiz, timeout=30)
            self.assertTrue(res["ok"], res)
            self.assertEqual(res["job"]["estado"], "ok")


if __name__ == "__main__":
    unittest.main()

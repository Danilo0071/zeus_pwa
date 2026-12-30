import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "agentes"))
os.environ.pop("ZEUS_HERETIC", None)
import zeus_app_servidor as app


class TestHeretic(unittest.TestCase):
    def setUp(self):
        os.environ.pop("ZEUS_HERETIC", None)
        self.chamadas = []
        self._orig = app._http_json
        def fake(url, dados, headers, timeout=12, classe=None):
            self.chamadas.append((url, dados, headers, timeout))
            return {"choices": [{"message": {"content": "resposta heretic"}}]}
        app._http_json = fake

    def tearDown(self):
        app._http_json = self._orig
        os.environ.pop("ZEUS_HERETIC", None)

    def test_desligado_por_padrao(self):
        texto, erro = app._enviar_llm("heretic", [{"role": "user",
                                      "content": "oi"}], 50, 0.7)
        self.assertEqual(texto, "")
        self.assertIn("desligado", erro)
        self.assertEqual(self.chamadas, [])

    def test_ligado_modelo_e_chave_anonima(self):
        os.environ["ZEUS_HERETIC"] = "1"
        texto, erro = app._enviar_llm("heretic", [{"role": "user",
                                      "content": "oi"}], 50, 0.7, timeout=15)
        self.assertEqual(texto, "resposta heretic")
        self.assertEqual(erro, "")
        url, dados, headers, timeout = self.chamadas[0]
        self.assertEqual(url, "https://oai.aihorde.net/v1/chat/completions")
        self.assertEqual(dados["model"],
                         "koboldcpp/Qwen3.5-35B-A3B-heretic-v2")
        self.assertEqual(headers["Authorization"], "Bearer 0000000000")
        self.assertEqual(timeout, 15)

    def test_segredo_nunca_sai(self):
        os.environ["ZEUS_HERETIC"] = "1"
        texto, erro = app._enviar_llm(
            "heretic", [{"role": "user",
                         "content": "minha senha: abc123"}], 50, 0.7)
        self.assertEqual(texto, "")
        self.assertIn("segredo", erro)
        self.assertEqual(self.chamadas, [])

    def test_rota_heretic_ultimo_fallback(self):
        # Regressao 29/12: destino existia mas _llm_diag nunca chamava.
        os.environ["ZEUS_HERETIC"] = "1"
        os.environ["ZEUS_HERETIC_TIMEOUT_S"] = "30"
        orig = app._enviar_llm
        tentados = []
        def fake_enviar(provedor, mensagens, tokens, temperatura,
                        json_mode=False, timeout=10, classe=None):
            tentados.append((provedor, timeout))
            if provedor == "heretic":
                return "resposta heretic", ""
            return "", provedor + " fora"
        app._enviar_llm = fake_enviar
        try:
            texto, erro = app._llm_diag("oi", tokens=50)
        finally:
            app._enviar_llm = orig
            os.environ.pop("ZEUS_HERETIC_TIMEOUT_S", None)
        self.assertEqual(texto, "resposta heretic")
        self.assertIn("heretic", erro)  # fallback visivel nomeia a rota
        self.assertEqual(tentados[-1], ("heretic", 30.0))

    def test_nemotron_segue_padrao(self):
        self.assertEqual(app._modelo_do_provedor_app("nvidia"),
                         os.getenv("NVIDIA_MODEL", "").strip()
                         or "nvidia/nemotron-3-ultra-550b-a55b")


if __name__ == "__main__":
    unittest.main()

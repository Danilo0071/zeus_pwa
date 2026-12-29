import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "agentes"))
os.environ.pop("ZEUS_HERETIC", None)
import zeus_app_servidor as app


class TestHeretic(unittest.TestCase):
    def setUp(self):
        os.environ.pop("ZEUS_HERETIC", None)
        self.chamadas = []
        self._orig = app._http_json
        def fake(url, dados, headers, timeout=12):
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
        self.assertEqual((texto, erro), ("resposta heretic", ""))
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

    def test_nemotron_segue_padrao(self):
        self.assertEqual(app._modelo_do_provedor_app("nvidia"),
                         os.getenv("NVIDIA_MODEL", "").strip()
                         or "nvidia/nemotron-3-ultra-550b-a55b")


if __name__ == "__main__":
    unittest.main()

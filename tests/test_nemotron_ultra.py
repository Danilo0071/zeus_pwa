import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "agentes"))
import zeus_interpretacao_llm as z

class TestNemotronUltra(unittest.TestCase):
    def test_padrao_ultra_e_nvidia_primeiro(self):
        self.assertEqual(z.MODELO_PADRAO, "nvidia/nemotron-3-ultra-550b-a55b")
        self.assertEqual(z.PROVEDORES["nvidia"]["modelo"], z.MODELO_PADRAO)
        self.assertEqual(z.ORDEM_PADRAO[0], "nvidia")
        self.assertNotIn("venice", z.ORDEM_PADRAO)
    def test_env_sobrepoe(self):
        os.environ["NVIDIA_MODEL"] = "modelo-teste"
        try:
            self.assertEqual(os.getenv(z.MODELO_ENV), "modelo-teste")
        finally:
            del os.environ["NVIDIA_MODEL"]

if __name__ == "__main__":
    unittest.main()

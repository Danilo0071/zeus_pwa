import sys, time, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from agentes.zeus_cerebro_guard import (
    MODELO_NEMOTRON_ULTRA, modelo_nvidia, ordem_provedores,
    executor_busca_web, log_prova)

class TestCerebroGuard(unittest.TestCase):
    def test_ultra_padrao_e_lightning_nao_sobrescreve(self):
        self.assertEqual(modelo_nvidia({}), MODELO_NEMOTRON_ULTRA)
        self.assertEqual(modelo_nvidia({"NVIDIA_MODEL": "nvidia/nemotron-3-nano-30b-a3b-lightning"}),
                         MODELO_NEMOTRON_ULTRA)
        self.assertEqual(modelo_nvidia({"NVIDIA_MODEL": MODELO_NEMOTRON_ULTRA}),
                         MODELO_NEMOTRON_ULTRA)

    def test_nemotron_principal_tarefa_heretic_ultimo(self):
        self.assertEqual(ordem_provedores("tarefa")[0], "nvidia")
        self.assertEqual(ordem_provedores("codigo")[0], "nvidia")
        for classe in ("tarefa", "conversa", "midia"):
            self.assertEqual(ordem_provedores(classe)[-1], "heretic")

    def test_busca_web_usa_buscar_web_nunca_v90(self):
        chamadas = []
        ns = {"_buscar_web": lambda q: chamadas.append(q) or "resultado",
              "_buscar_web_v90": lambda q: "ERRADO"}
        self.assertEqual(executor_busca_web(ns)({"consulta": "dolar hoje"}), "resultado")
        self.assertEqual(chamadas, ["dolar hoje"])

    def test_busca_sem_executor_falha_claro(self):
        with self.assertRaises(RuntimeError):
            executor_busca_web({"_buscar_web_v90": lambda q: "x"})

    def test_log_prova_tem_provedor_modelo_ms(self):
        log = log_prova("nvidia", MODELO_NEMOTRON_ULTRA, time.monotonic(), "busca_web")
        self.assertIn("provedor=nvidia", log)
        self.assertIn("modelo=" + MODELO_NEMOTRON_ULTRA, log)
        self.assertIn("ms=", log); self.assertIn("ferramenta=busca_web", log)

if __name__ == "__main__":
    unittest.main()

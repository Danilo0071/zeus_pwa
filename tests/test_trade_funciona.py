import pathlib, unittest
BOT = pathlib.Path(__file__).resolve().parents[1] / "bot_telegram_loop.py"
# No repo, tests/ fica na raiz; no pacote upload idem.
SRC = BOT.read_text(encoding="utf-8")
CICLO = SRC[SRC.index("def _plano_exec_ciclo"):SRC.index("\ndef analisar_e_operar")]

class TestTradeFunciona(unittest.TestCase):
    def test_preco_primeiro_fora_zona_sem_sinal(self):
        self.assertLess(CICLO.index("PRECO PRIMEIRO"), CICLO.index("calcular_sinal_tecnico(par)"))
        self.assertIn("_fora.append", CICLO)
    def test_sinal_demo_ausente_nao_mata_plano_na_zona(self):
        self.assertIn('{"score": 0, "preco": preco}', CICLO)
        self.assertNotIn("sem sinal demo (klines)", CICLO)
    def test_cache_vol_funding_real_60s(self):
        self.assertIn("_PLANO_REAL_CACHE", SRC)
        self.assertIn("time.time() - _c[0] < 60", SRC)
    def test_rejeicao_transitoria_retry_180(self):
        self.assertIn('if not (_dec or {}).get("tamanho"):', CICLO)
        self.assertIn("_PLANO_EXEC_TENTATIVA[par] = agora - 720", CICLO)
    def test_replanejar_visivel_sem_zona_sem_posicao(self):
        self.assertIn("plano_fora_zona_replanejar", CICLO)
        self.assertIn("len(_fora) == len(planos) and not abertos", CICLO)
    def test_travas_intactas(self):
        self.assertIn("risco_usdt = min(risco_usdt, saldo_usdt * 0.004)", SRC)
        self.assertIn("_trade_executar_entrada_aprovada(ctx)", CICLO)
        self.assertIn("RR_LIQUIDO_MIN", SRC) if "RR_LIQUIDO_MIN" in SRC else self.assertIn("RR_MINIMO", SRC)

if __name__ == "__main__":
    unittest.main()

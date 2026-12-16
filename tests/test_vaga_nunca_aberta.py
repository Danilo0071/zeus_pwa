import pathlib, sys, unittest
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from agentes.zeus_plano_exec import reconciliar_planos, PLANOS_MAX

def cand(par, preco=100.0):
    return {"par": par, "lado": "BUY", "preco": preco, "score_tecnico": 4,
            "vol_ratio": 1.5, "funding_pct": 0.005, "stop_pct": 1.5, "tp_pct": 4.5}

class TestVaga(unittest.TestCase):
    def test_2_vagas_arma_top2(self):
        finais, acoes = reconciliar_planos([], [cand("TAOUSDT",151.2), cand("ENAUSDT",0.099)],
                                           vagas_livres=2, abertos=[], agora_ts=1797423000)
        self.assertEqual({p["par"] for p in finais}, {"TAOUSDT","ENAUSDT"})
        self.assertEqual(sum(a["acao"]=="auto_armado" for a in acoes), 2)
    def test_teto_cheio_mira_velha_nao_trava_vaga(self):
        velhos=[{"par":f"OLD{i}USDT","lado":"BUY","zona_min":10,"zona_max":10.1,
                 "stop_pct":1.5,"tp_pct":4.5,"margem_max_pct":20,"vol_min":0.85}
                for i in range(PLANOS_MAX)]
        precos={p["par"]:20.0 for p in velhos}
        finais, acoes = reconciliar_planos(velhos, [cand("TAOUSDT",151.2)],
                                           precos=precos, vagas_livres=1, abertos=[], agora_ts=1797423000)
        self.assertIn("TAOUSDT", [p["par"] for p in finais])
        self.assertTrue(any(a["acao"]=="mira_removida_vaga" for a in acoes))
    def test_bot_wake_e_cooldown_por_simbolo(self):
        bot=(pathlib.Path(__file__).resolve().parents[1]/"bot_telegram_loop.py").read_text()
        self.assertIn("wake NUNCA descartado", bot)
        self.assertIn('_k("cooldown_ate", simbolo)', bot)
        self.assertIn('"planos_armados"', bot)
        # clear antes da varredura, nunca depois
        trecho=bot.split("def rotina_vigia_varredura")[1][:600]
        self.assertLess(trecho.index("clear()"), trecho.index("_vigia_varredura_20min()"))
if __name__=="__main__":
    unittest.main()

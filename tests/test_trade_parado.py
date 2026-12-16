import json, os, sys, unittest
_AQUI = os.path.dirname(os.path.abspath(__file__))
for _c in (os.path.join(_AQUI, "..", "agentes"), os.path.join(_AQUI, "..", "upload", "agentes")):
    if os.path.isdir(_c):
        sys.path.insert(0, _c); break
import zeus_plano_exec as P
import zeus_vigia as V

ENA = {"par": "ENAUSDT", "lado": "BUY", "zona_min": 0.098, "zona_max": 0.099,
       "stop_pct": 1.5, "tp_pct": 3.3, "margem_max_pct": 25, "vol_min": 0.85,
       "expira_em": "2026-12-16T23:59:00-03:00", "motivo": "correcao"}

class TestTradeParado(unittest.TestCase):
    def test_ena_zona_rr_com_funding_adverso_no_veto(self):
        # custo = 0,10 + funding adverso 0,05 (teto do veto): tp 3,1
        # dava RRliq 1,79 (barrado); tp 3,3 da 1,91 (passa).
        pl = P.carregar_planos_exec({"planos": [ENA]}, agora_ts=0)[0]
        ok, motivo, rr = P.avaliar_plano(pl, 0.0988, 1.0, 0.05, 0.15, score=2)
        self.assertTrue(ok, motivo); self.assertGreaterEqual(rr, 1.8)
        velho = dict(ENA, tp_pct=3.1)
        pl2 = P.carregar_planos_exec({"planos": [velho]}, agora_ts=0)[0]
        self.assertFalse(P.avaliar_plano(pl2, 0.0988, 1.0, 0.05, 0.15, score=2)[0])

    def test_vigia_plano_score_zero_vira_candidato(self):
        # Regressao 15/12: ENA na zona score 0 era pulado (lado None)
        # antes do bloco do plano armado.
        orig_u, orig_a = V.buscar_universo_24h, V.analisar_par
        V.buscar_universo_24h = lambda http_get: ([{
            "par": "ENAUSDT", "preco": 0.0988, "variacao_24h_pct": -1.0,
            "volume_24h_usdt": 50000000.0}], None)
        V.analisar_par = lambda http_get, par, agora=None: {
            "score_tecnico": 0, "componentes": {}, "preco": 0.0988,
            "funding_pct": 0.01}
        try:
            planos = json.dumps({"planos": [ENA]})
            r = V.varredura_leque_20min(lambda *a, **k: None,
                                        ["XMRUSDT", "STRKUSDT"], "grupo",
                                        agora=1797349200, planos=planos)
        finally:
            V.buscar_universo_24h, V.analisar_par = orig_u, orig_a
        pars = [(c["par"], c.get("origem")) for c in r["candidatos"]]
        self.assertIn(("ENAUSDT", "plano_armado"), pars)

if __name__ == "__main__":
    unittest.main()

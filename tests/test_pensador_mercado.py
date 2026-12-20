import os
import sys
import unittest
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "agentes"))
import zeus_pensador_mercado as pm

AGORA = datetime(2026, 12, 19, 11, 18, tzinfo=timezone(timedelta(hours=-3)))


def snap(**kw):
    base = {
        "agora": AGORA.isoformat(), "vaga_livre": True,
        "posicao_aberta": True,
        "mercado": {
            "usdt_supply_7d_pct": -0.8, "usdt_peg": 0.9994,
            "etf_btc_eth_3d_usd_mi": 92, "dxy_1d_pct": 0.2,
            "juros10a_1d_bp": 3, "ouro_1d_pct": 0.2,
            "petroleo_1d_pct": 0.5, "liquidacoes_short_pct_24h": 85,
            "funding_btc_pct_8h": 0.01,
        },
        "candidatos": [{
            "par": "LDOUSDT", "preco": 0.220, "zona_min": 0.218,
            "zona_max": 0.221, "rr_liquido": 2.2, "spread_pct": 0.04,
            "funding_pct_8h": 0.01, "volume_ratio": 0.31,
            "catalisador": True, "score_tecnico": 2,
        }],
        "sinais": [{
            "moeda": "ETH", "direcao": 1, "forca": 0.8,
            "confianca": 0.8, "fonte": "ETF flows 18/12",
            "titulo": "ETF ETH positivo 2 dias",
            "ts": (AGORA - timedelta(hours=1)).isoformat(),
        }],
        "eventos": [],
    }
    base.update(kw)
    return base


class TestPensadorMercado(unittest.TestCase):
    def test_macro_drenagem_negativa(self):
        m = pm.score_macro(snap()["mercado"])
        self.assertLess(m["score"], 0)
        self.assertEqual(m["faltando"], [])

    def test_peg_quebrado_anomalia_5min(self):
        s = snap(mercado=dict(snap()["mercado"], usdt_peg=0.994))
        self.assertEqual(pm.cadencia_seg(s), 300)

    def test_cadencia_ativa_20min_com_posicao(self):
        self.assertEqual(pm.cadencia_seg(snap()), 1200)

    def test_cadencia_calma_60min(self):
        s = snap(vaga_livre=False, posicao_aberta=False)
        self.assertEqual(pm.cadencia_seg(s), 3600)

    def test_sessoes_sabado_sem_etf(self):
        s = pm.sessoes_abertas(AGORA)  # 19/12/2026 sabado
        self.assertTrue(s["fim_de_semana_sem_etf"])
        self.assertFalse(s["eua_etf_bolsa"])

    def test_tese_long_com_gates_e_metade_volume_baixo(self):
        s = snap(mercado=dict(snap()["mercado"], usdt_supply_7d_pct=0.8,
                              etf_btc_eth_3d_usd_mi=600, dxy_1d_pct=-0.5,
                              liquidacoes_short_pct_24h=60))
        r = pm.avaliar_antecipacao(s)
        self.assertEqual(r["acao"], "LONG")
        self.assertEqual(r["par"], "LDOUSDT")
        self.assertLessEqual(r["probabilidade"], 0.78)
        self.assertIn(r["tamanho_sugerido_margem_pct"], (5, 10, 20))
        self.assertTrue(r["invalidacao"])

    def test_fora_da_zona_wait_nao_persegue(self):
        c = [dict(snap()["candidatos"][0], preco=0.2232)]
        r = pm.avaliar_antecipacao(snap(candidatos=c))
        self.assertEqual(r["acao"], "WAIT")
        self.assertEqual(r["tamanho_sugerido_margem_pct"], 0)

    def test_rr_abaixo_wait(self):
        c = [dict(snap()["candidatos"][0], rr_liquido=1.75)]
        self.assertEqual(pm.avaliar_antecipacao(snap(candidatos=c))["acao"],
                         "WAIT")

    def test_spread_acima_wait(self):
        c = [dict(snap()["candidatos"][0], spread_pct=0.337)]
        self.assertEqual(pm.avaliar_antecipacao(snap(candidatos=c))["acao"],
                         "WAIT")

    def test_funding_ausente_fail_closed(self):
        c = [dict(snap()["candidatos"][0], funding_pct_8h=None)]
        self.assertEqual(pm.avaliar_antecipacao(snap(candidatos=c))["acao"],
                         "WAIT")

    def test_sinal_velho_nao_antecipa(self):
        velho = [dict(snap()["sinais"][0],
                      ts=(AGORA - timedelta(days=3)).isoformat())]
        r = pm.avaliar_antecipacao(snap(sinais=velho))
        self.assertEqual(r["avaliados"][0]["sinais"], [])

    def test_sem_fonte_confianca_cortada(self):
        sem = [dict(snap()["sinais"][0], fonte="", confianca=1.0)]
        r = pm.avaliar_antecipacao(snap(sinais=sem))
        self.assertLess(r["avaliados"][0]["sinais"][0]["contribuicao"], 0.2)

    def test_evento_boato_vs_fato(self):
        ev = [{"data": "2026-12-26", "tipo": "unlock", "moeda": "LDO",
               "titulo": "unlock", "fonte": "calendario", "direcao": -1,
               "probabilidade": 0.9},
              {"data": "2026-12-19", "tipo": "lei", "moeda": "LDO",
               "titulo": "fato hoje", "fonte": "oficial", "direcao": 1,
               "probabilidade": 0.9}]
        r = pm.avaliar_antecipacao(snap(eventos=ev))
        fases = {e["titulo"]: e["fase"] for e in r["eventos_proximos"]}
        self.assertEqual(fases["unlock"], "boato")
        self.assertEqual(fases["fato hoje"], "fato")

    def test_calendario_fixo_leis(self):
        r = pm.avaliar_antecipacao(snap())
        datas = [e["data"] for e in r["eventos_proximos"]]
        self.assertIn("2027-01-08", datas)
        self.assertIn("2027-01-18", datas)

    def test_short_so_com_conviccao_e_gate(self):
        s = snap(sinais=[dict(snap()["sinais"][0], direcao=-1)],
                 mercado=dict(snap()["mercado"], usdt_supply_7d_pct=-2,
                              etf_btc_eth_3d_usd_mi=-600, dxy_1d_pct=1.0))
        c = [dict(snap()["candidatos"][0], score_tecnico=-3,
                  volume_ratio=1.2)]
        r = pm.avaliar_antecipacao(dict(s, candidatos=c))
        self.assertEqual(r["acao"], "SHORT")

    def test_prompt_proibe_inventar(self):
        p = pm.prompt_sintese(snap(), pm.avaliar_antecipacao(snap()))
        self.assertIn("PROIBIDO inventar", p)
        self.assertIn("dark web", p)

    def test_brier(self):
        b = pm.placar_brier([{"probabilidade": 0.7, "acertou": True},
                             {"probabilidade": 0.6, "acertou": False}])
        self.assertEqual(b["n"], 2)
        self.assertAlmostEqual(b["brier"], 0.225, places=3)

    def test_lixo_nao_levanta(self):
        self.assertEqual(pm.avaliar_antecipacao(None)["acao"], "WAIT")
        self.assertEqual(pm.avaliar_antecipacao({"candidatos": [1, None]})["acao"],
                         "WAIT")


if __name__ == "__main__":
    unittest.main(verbosity=2)

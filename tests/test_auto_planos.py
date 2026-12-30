"""Testes auto-replanejo/auto-arme (16/12). Sem rede.
Rodar: python3 -m pytest ~/workspace/agentes-trade-auto/tests -q
ou:    python3 ~/workspace/agentes-trade-auto/tests/test_auto_planos.py
"""
import os
import sys
import unittest
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "agentes"))
import zeus_plano_exec as pe  # noqa: E402
import zeus_vigia as vigia  # noqa: E402

AGORA = datetime(2026, 12, 16, 12, 0, tzinfo=timezone.utc).timestamp()


def cand(par="ENAUSDT", lado="BUY", preco=100.0, score=3, vol=1.4,
         rr_stop=1.2, rr_tp=3.0, funding=0.01, margem_legado=True):
    sug = {"par": par, "lado": lado, "zona_min": preco * 0.998,
           "zona_max": preco * 1.002, "stop_pct": rr_stop, "tp_pct": rr_tp}
    if margem_legado:
        sug["margem_pct"] = 20  # formato legado do vigia (bug)
    else:
        sug["margem_max_pct"] = 20
    return {"par": par, "lado": lado, "preco": preco, "score_tecnico": score,
            "vol_ratio": vol, "funding_pct": funding,
            "stop_pct": rr_stop, "tp_pct": rr_tp, "plano_sugerido": sug}


def plano(par="ENAUSDT", zmin=90.0, zmax=91.0, expira=None):
    # origem auto: estes testes cobrem o auto-replanejo/auto-arme; plano
    # manual (sem origem) tem prova propria em test_plano_manual_nao_recenter.
    return {"par": par, "lado": "BUY", "zona_min": zmin, "zona_max": zmax,
            "stop_pct": 1.2, "tp_pct": 3.0, "margem_max_pct": 20,
            "vol_min": 0.85, "expira_em": expira, "motivo": "velho",
            "origem": "auto"}


class TestCandidatoParaPlano(unittest.TestCase):
    def test_legado_margem_pct_vira_plano_executavel(self):
        # Causa-raiz: margem_pct era descartado por carregar_planos_exec.
        p, motivo = pe.candidato_para_plano(cand(), AGORA)
        self.assertIsNotNone(p, motivo)
        self.assertEqual(p["margem_max_pct"], 20)
        self.assertTrue(p["zona_min"] <= 100.0 <= p["zona_max"])
        carregados = pe.carregar_planos_exec({"planos": [p]}, AGORA)
        self.assertEqual(len(carregados), 1)  # roundtrip executor
        ok, motivo, rr = pe.avaliar_plano(
            carregados[0], 100.0, 1.4, 0.01, 0.10, score=3)
        self.assertTrue(ok, motivo)
        self.assertGreaterEqual(rr, 1.8)

    def test_gates_fail_closed(self):
        # Danilo 21/12: score>=2 revertido; score +1 com direcao passa.
        p1, motivo1 = pe.candidato_para_plano(cand(score=1), AGORA)
        self.assertIsNotNone(p1, motivo1)
        self.assertEqual(p1["lado"], "BUY")
        casos = [
            (cand(score=-3), "score"),
            (cand(vol=0.5), "volume"), (cand(rr_tp=1.5), "RR"),
            (cand(funding=0.06), "funding adverso"),
            (cand(funding=-0.20), "funding extremo"),
            (cand(par="MUUSDT"), "nao executavel"),
            (cand(lado="SELL", score=-3, funding=-0.06), "funding adverso"),
        ]
        for c, trecho in casos:
            p, motivo = pe.candidato_para_plano(c, AGORA)
            self.assertIsNone(p, (c, motivo))
            self.assertIn(trecho, motivo)


class TestReconciliar(unittest.TestCase):
    def test_fora_da_zona_mais_1pct_replaneja_com_fresco(self):
        finais, acoes = pe.reconciliar_planos(
            [plano()], [cand(preco=100.0)], precos={"ENAUSDT": 100.0},
            vagas_livres=1, agora_ts=AGORA)
        self.assertEqual([a["acao"] for a in acoes
                          if a["acao"] != "caca_a_mais_sem_setup"],
                         ["replanejado"])
        self.assertTrue(finais[0]["zona_min"] <= 100.0 <= finais[0]["zona_max"])
        self.assertEqual(finais[0]["origem"], "auto_replanejado")
        self.assertEqual(len(pe.carregar_planos_exec(
            {"planos": finais}, AGORA)), 1)

    def test_perto_da_zona_nao_mexe(self):
        perto = plano(zmin=99.0, zmax=99.5)  # preco 100 = 0,5% longe
        finais, acoes = pe.reconciliar_planos(
            [perto], [cand()], precos={"ENAUSDT": 100.0},
            vagas_livres=1, agora_ts=AGORA)
        self.assertEqual(finais, [perto])
        self.assertNotIn("replanejado", [a["acao"] for a in acoes])
        self.assertNotIn("auto_armado", [a["acao"] for a in acoes])
        self.assertEqual([a["acao"] for a in acoes],
                         ["caca_a_mais_sem_setup"])

    def test_vencido_com_fresco_replaneja_sem_fresco_sai_com_acao(self):
        venc = (datetime.fromtimestamp(AGORA, timezone.utc)
                - timedelta(hours=1)).isoformat()
        finais, acoes = pe.reconciliar_planos(
            [plano(expira=venc)], [cand()], vagas_livres=1, agora_ts=AGORA)
        self.assertEqual(acoes[0]["acao"], "replanejado")
        finais, acoes = pe.reconciliar_planos(
            [plano(expira=venc)], [], vagas_livres=0, agora_ts=AGORA)
        self.assertEqual(finais, [])
        self.assertEqual(acoes[0]["acao"], "expirado")

    def test_longe_sem_fresco_fica_mira_e_vaga_arma_outro(self):
        finais, acoes = pe.reconciliar_planos(
            [plano()], [cand(par="ARBUSDT")], precos={"ENAUSDT": 100.0},
            vagas_livres=1, agora_ts=AGORA)
        pares = {p["par"] for p in finais}
        self.assertEqual(pares, {"ENAUSDT", "ARBUSDT"})  # mira + armado
        self.assertIn("auto_armado", [a["acao"] for a in acoes])

    def test_auto_arma_top2_vaga_livre_e_top1_com_uma_vaga(self):
        cands = [cand("ENAUSDT", score=2, vol=1.0),
                 cand("ARBUSDT", score=4, vol=2.0),
                 cand("LTCUSDT", score=3, vol=1.2)]
        finais, acoes = pe.reconciliar_planos(
            [], cands, vagas_livres=2, agora_ts=AGORA)
        self.assertEqual([p["par"] for p in finais],
                         ["ARBUSDT", "LTCUSDT"])  # qualidade RR*vol*|score|
        finais, _ = pe.reconciliar_planos(
            [], cands, vagas_livres=1, abertos=["ARBUSDT"], agora_ts=AGORA)
        self.assertEqual([p["par"] for p in finais], ["LTCUSDT"])

    def test_nao_duplica_plano_vigente_nem_arma_sem_gate(self):
        vigente = plano(zmin=99.5, zmax=100.5)
        finais, acoes = pe.reconciliar_planos(
            [vigente], [cand(), cand("ARBUSDT", vol=0.4)],
            precos={"ENAUSDT": 100.0}, vagas_livres=2, agora_ts=AGORA)
        self.assertEqual([p["par"] for p in finais], ["ENAUSDT"])
        self.assertIn("sem_candidato", [a["acao"] for a in acoes])


class TestVigia(unittest.TestCase):
    def test_carregar_planos_preserva_execucao_e_margem_legado(self):
        bruto = {"planos": [{"par": "ENAUSDT", "lado": "BUY",
                             "zona_min": 99, "zona_max": 101,
                             "stop_pct": 1.2, "tp_pct": 3.0,
                             "margem_pct": 25, "vol_min": 0.9}]}
        planos = vigia.carregar_planos(bruto, AGORA)
        self.assertEqual(planos[0]["stop_pct"], 1.2)
        self.assertEqual(planos[0]["margem_max_pct"], 25)
        self.assertEqual(planos[0]["vol_min"], 0.9)

    def test_vencidos_brutos_voltam_p_replanejar(self):
        venc = (datetime.fromtimestamp(AGORA, timezone.utc)
                - timedelta(hours=2)).isoformat()
        bruto = {"planos": [{"par": "ENAUSDT", "lado": "BUY",
                             "zona_min": 90, "zona_max": 91,
                             "expira_em": venc}]}
        self.assertEqual(vigia.carregar_planos(bruto, AGORA), [])
        self.assertEqual(
            [p["par"] for p in vigia._planos_vencidos_brutos(bruto, AGORA)],
            ["ENAUSDT"])




class TestVarreduraIntegracao(unittest.TestCase):
    def test_varredura_replaneja_longe_e_arma_top_p_vaga(self):
        uni = [{"par": p, "preco": 100.0, "variacao_24h_pct": 3.0,
                "volume_24h_usdt": 5e7, "funding_pct": 0.01}
               for p in ("ENAUSDT", "ARBUSDT", "LTCUSDT")]
        scores = {"ENAUSDT": 2, "ARBUSDT": 4, "LTCUSDT": 3}
        orig_u, orig_a = vigia.buscar_universo_24h, vigia.analisar_par
        vigia.buscar_universo_24h = lambda h, volume_min_usdt=None: (uni, None)
        vigia.analisar_par = lambda h, par, agora=None: {
            "preco": 100.0, "score_tecnico": scores.get(par, 0),
            "componentes": {}, "vol_ratio": 1.5, "funding_pct": 0.01,
            "rsi_15m": 55, "ema200_dist_pct": 1.0, "atr_15m_pct": 0.8,
            "dist_resistencia_72h_pct": 3.0, "dist_suporte_72h_pct": 3.0}
        try:
            r = vigia.varredura_leque_20min(
                None, ["BTCUSDT", "ETHUSDT"], "grupo", agora=AGORA,
                planos=[{"par": "ENAUSDT", "lado": "BUY", "zona_min": 90,
                         "zona_max": 91, "stop_pct": 1.2, "tp_pct": 3.0,
                         "margem_max_pct": 20}], abertos=[])
        finally:
            vigia.buscar_universo_24h, vigia.analisar_par = orig_u, orig_a
        # Rollback 15/12 (test_rollback_1512): auto-arme/auto-replanejo
        # desligados no vigia; candidato vira sugestao, nunca plano sozinho.
        acoes_tipos = [a["acao"] for a in r["acoes_auto"]]
        self.assertEqual(acoes_tipos[0], "auto_desligado_rollback_1512")
        self.assertNotIn("replanejado", acoes_tipos)
        self.assertNotIn("auto_armado", acoes_tipos)
        self.assertEqual(r["planos_finais_auto"], [])
        self.assertEqual(len(pe.carregar_planos_exec(
            {"planos": r["planos_finais_auto"]}, AGORA)), 0)

if __name__ == "__main__":
    unittest.main(verbosity=2)

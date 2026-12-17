import os, sys, time
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "agentes"))
from zeus_plano_exec import reconciliar_planos

AGORA = time.time()
CAND_FIL = {"par": "FILUSDT", "lado": "BUY", "preco": 0.3845,
            "score_tecnico": 3, "vol_ratio": 1.35, "funding_pct": 0.0032,
            "stop_pct": 1.2, "tp_pct": 4.5,
            "plano_sugerido": {"par": "FILUSDT", "lado": "BUY",
                               "zona_min": 0.38315425, "zona_max": 0.38584575,
                               "stop_pct": 1.2, "tp_pct": 4.5,
                               "margem_max_pct": 20, "vol_min": 0.85}}
PLANO_MANUAL = {"par": "FILUSDT", "lado": "BUY", "zona_min": 0.375,
                "zona_max": 0.378, "stop_pct": 2.4, "tp_pct": 5.3,
                "margem_max_pct": 20, "vol_min": 0.85,
                "expira_em": "2026-12-17T18:00:00-03:00",
                "motivo": "FIL LONG correcao suporte zona baixa"}

def test_manual_fora_zona_nao_recenter():
    finais, acoes = reconciliar_planos(
        [dict(PLANO_MANUAL)], [dict(CAND_FIL)],
        precos={"FILUSDT": 0.3845}, vagas_livres=1, abertos=["LTCUSDT"],
        agora_ts=AGORA)
    assert len(finais) == 1
    assert finais[0]["zona_max"] == 0.378, finais
    assert not any(a["acao"] in ("replanejado", "auto_armado") for a in acoes), acoes

def test_manual_vencido_nao_rearma_mesmo_par():
    p = dict(PLANO_MANUAL, expira_em="2026-12-15T18:00:00-03:00")
    finais, acoes = reconciliar_planos(
        [p], [dict(CAND_FIL)], precos={"FILUSDT": 0.3845},
        vagas_livres=1, abertos=[], agora_ts=AGORA)
    assert finais == [], finais

def test_auto_fora_zona_replaneja():
    p = dict(PLANO_MANUAL, origem="auto")
    finais, acoes = reconciliar_planos(
        [p], [dict(CAND_FIL)], precos={"FILUSDT": 0.3845},
        vagas_livres=1, abertos=["LTCUSDT"], agora_ts=AGORA)
    assert any(a["acao"] == "replanejado" for a in acoes), acoes
    assert finais[0]["zona_min"] > 0.38, finais

def test_vaga_livre_arma_outro_par():
    cand = dict(CAND_FIL, par="ENAUSDT", preco=0.0993,
                plano_sugerido=dict(CAND_FIL["plano_sugerido"], par="ENAUSDT"))
    finais, acoes = reconciliar_planos(
        [dict(PLANO_MANUAL)], [dict(CAND_FIL), cand],
        precos={"FILUSDT": 0.3845, "ENAUSDT": 0.0993},
        vagas_livres=1, abertos=["LTCUSDT"], agora_ts=AGORA)
    assert any(a["acao"] == "auto_armado" and a["par"] == "ENAUSDT"
               for a in acoes), acoes
    assert all(f["zona_max"] != 0.38584575 for f in finais), finais

if __name__ == "__main__":
    for nome, fn in sorted(globals().items()):
        if nome.startswith("test_"):
            fn(); print("OK", nome)

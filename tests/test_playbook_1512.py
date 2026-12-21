"""Danilo 21/12 16:26: volta playbook 15/12 + escada corrigida,
pinga aposentado p/ entrada nova, A+ RR>=1,6 c/ catalisador/anomalia."""
import importlib.util
import pathlib

_spec = importlib.util.spec_from_file_location(
    "zeus_plano_exec",
    pathlib.Path(__file__).resolve().parents[1] / "agentes" / "zeus_plano_exec.py")
z = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(z)


def _plano(balcao=None, stop=1.5, tp=3.3, **extra):
    item = {"par": "XMRUSDT", "lado": "BUY", "zona_min": 345, "zona_max": 350,
            "stop_pct": stop, "tp_pct": tp, "margem_pct": 25.0,
            "vol_min": 0.85, "expira_em": "2027-01-01T00:00:00-03:00",
            "origem": "manual_muse"}
    if balcao:
        item["balcao"] = balcao
    item.update(extra)
    planos = z.carregar_planos_exec({"planos": [item]})
    assert len(planos) == 1, planos
    return planos[0]


def test_playbook_1512_xmr_entra():
    ok, mot, rr = z.avaliar_plano(_plano(), 348.7, 1.0, 0.0, 0.10)
    assert ok and rr >= 1.8, mot


def test_pinga_aposentado_entrada_nova():
    p = _plano("pinga", stop=0.6, tp=1.35, margem_pct=5.0,
               alvo_liquido_usd=2.5, risco_liquido_max_usd=1.5)
    ok, mot, _ = z.avaliar_plano(p, 348.7, 1.0, 0.0, 0.10)
    assert not ok and "pinga aposentado" in mot


def test_grande_a_mais_rr16_com_catalisador():
    # stop1,5 tp2,66 custo0,10 -> RRliq (2,56)/(1,60)=1,6
    p = _plano("grande", tp=2.66, catalisador=True)
    ok, mot, rr = z.avaliar_plano(p, 348.7, 1.0, 0.0, 0.10)
    assert ok and abs(rr - 1.6) < 1e-9, mot


def test_grande_sem_catalisador_nem_anomalia_barra():
    p = _plano("grande", tp=2.66)
    ok, mot, _ = z.avaliar_plano(p, 348.7, 1.0, 0.0, 0.10)
    assert not ok and "catalisador datado ou anomalia" in mot


def test_grande_anomalia_libera_e_rr_abaixo_barra():
    p = _plano("grande", tp=2.66, anomalia=True)
    assert p["anomalia"] is True
    ok, mot, _ = z.avaliar_plano(p, 348.7, 1.0, 0.0, 0.10)
    assert ok, mot
    p2 = _plano("grande", tp=2.5, anomalia=True)
    ok2, mot2, _ = z.avaliar_plano(p2, 348.7, 1.0, 0.0, 0.10)
    assert not ok2 and "1,6" in mot2


def test_vol_085_playbook_intacto():
    ok, mot, _ = z.avaliar_plano(_plano(), 348.7, 0.59, 0.0, 0.10)
    assert not ok and "volume" in mot


def _cand(par="TAUSDT", **kw):
    c = {"par": par, "lado": "SELL", "preco": 0.10, "score_tecnico": -3,
         "vol_ratio": 1.2, "funding_pct": 0.01, "stop_pct": 1.5,
         "tp_pct": 2.66, "variacao_24h_pct": 2.0, "rsi": 60,
         "ema200_dist_pct": 1.0}
    c.update(kw)
    return c


def test_caca_calendario_unlock_vence():
    plano, mot = z.escolher_caca_a_mais(
        [_cand(), _cand("FILUSDT", score_tecnico=-2)],
        calendario={"TAUSDT": {"tipo": "unlock"}})
    assert plano["par"] == "TAUSDT" and plano["balcao"] == "grande"
    assert plano["catalisador"] is True and "calendario:unlock" in mot
    assert plano["zona_min"] < 0.10 < plano["zona_max"]


def test_caca_anomalia_e_fallback():
    plano, mot = z.escolher_caca_a_mais([_cand(vol_5m_ratio=6.0, oi_var_1h_pct=7.0)])
    assert plano["anomalia"] is True and "anomalia" in mot
    plano2, mot2 = z.escolher_caca_a_mais([_cand()])
    assert plano2["fallback_caca"] is True and "fallback" in mot2
    ok, m, rr = z.avaliar_plano(
        z.carregar_planos_exec({"planos": [dict(
            plano2, margem_pct=plano2["margem_max_pct"]) ]})[0],
        0.10, 1.2, 0.01, 0.10, score=-3)
    assert ok and rr >= 1.6 - 1e-9, m


def test_caca_nao_forca_lixo():
    plano, mot = z.escolher_caca_a_mais([_cand(tp_pct=2.0), _cand("XUSDT", vol_ratio=0.5)])
    assert plano is None and "nao forcar lixo" in mot


def test_reconciliar_arma_um_grande():
    finais, acoes = z.reconciliar_planos(
        [], [_cand(evento_calendario="listing")], precos={"TAUSDT": 0.10},
        vagas_livres=1, calendario={"TAUSDT": {"tipo": "listing"}})
    assert any(p.get("balcao") == "grande" for p in finais), acoes


def test_caca_8h_rr145_so_terceira_vaga():
    # stop1,5 tp2,42 custo0,10 -> RRliq 2,32/1,60=1,45
    cand = _cand(tp_pct=2.42)
    plano, mot = z.escolher_caca_a_mais([cand], horas_sem_grande=7.9)
    assert plano is None and "1,6" in mot
    plano, mot = z.escolher_caca_a_mais([cand], horas_sem_grande=8.0)
    assert plano["balcao"] == "grande" and plano["caca_8h"] is True, mot
    ok, m, rr = z.avaliar_plano(
        z.carregar_planos_exec({"planos": [dict(
            plano, margem_pct=plano["margem_max_pct"]) ]})[0],
        0.10, 1.2, 0.01, 0.10, score=-3)
    assert ok and abs(rr - 1.45) < 1e-9, m
    # sem flag, grande segue 1,6; vaga comum segue 1,8
    p = _plano("grande", tp=2.42, fallback_caca=True)
    ok2, mot2, _ = z.avaliar_plano(p, 348.7, 1.0, 0.0, 0.10)
    assert not ok2 and "1,6" in mot2
    p3 = _plano(tp=2.42, caca_8h=True)
    ok3, mot3, _ = z.avaliar_plano(p3, 348.7, 1.0, 0.0, 0.10)
    assert not ok3 and "1,8" in mot3


def test_caca_8h_gates_intactos():
    for kw in ({"vol_ratio": 0.5}, {"funding_pct": -0.09},
               {"ema200_dist_pct": -4.0}, {"score_tecnico": -1}):
        plano, _ = z.escolher_caca_a_mais(
            [_cand(tp_pct=2.42, **kw)], horas_sem_grande=24)
        assert plano is None, kw

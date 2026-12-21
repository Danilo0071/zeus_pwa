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

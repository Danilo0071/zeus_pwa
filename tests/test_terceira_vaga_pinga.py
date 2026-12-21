"""Danilo 21/12: 3 vagas (2 pinga + 1 grande exclusiva), margem total
fixa 20% e pinga fecha em +US$2,50 liquidos, risco max US$1,50."""
import ast, json, pathlib, sys
ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "agentes"))
import zeus_plano_exec as z
import zeus_sentimento as sent
import zeus_painel_trader as painel

def _const(path, name):
    tree = ast.parse((ROOT / path).read_text())
    for node in tree.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 \
                and isinstance(node.targets[0], ast.Name) \
                and node.targets[0].id == name:
            return ast.literal_eval(node.value)
    raise AssertionError(name)

def test_tres_vagas_margem_total_20():
    for f in ("bot_telegram_loop.py", "bot_telegram.py"):
        assert _const(f, "MAX_OPEN_POSITIONS") == 3
        assert _const(f, "MARGEM_TOTAL_MAX_PCT") == 0.20  # nao 30%
    assert _const("agentes/zeus_vigia.py", "LEQUE_MAX_MOEDAS") == 3
    assert sent.LEQUE_MAX_MOEDAS == 3

def test_leque_tres_pares_nao_corta_terceiro():
    dados = {"leque": {"vagas": [{"par": "AAAUSDT"}, {"par": "BBBUSDT"},
                                  {"par": "CCCUSDT"}, {"par": "DDDUSDT"}]}}
    assert sent.leque_pares(dados) == ["AAAUSDT", "BBBUSDT", "CCCUSDT"]
    assert "3 vagas do grupo" in sent.leque_resumo(dados)
    vagas = painel._leque_vagas(dados["leque"])
    assert [v["par"] for v in vagas] == ["AAAUSDT", "BBBUSDT", "CCCUSDT"]
    ok, msg = sent.definir_vaga(dados, "EEEUSDT", "grande A+", vaga=2)
    assert ok, msg
    ok, _ = sent.definir_vaga(dados, "EEEUSDT", "x", vaga=3)
    assert not ok

def _plano(balcao=None, tp=1.1, stop=0.5):
    item = {"par": "HYPEUSDT", "lado": "BUY", "zona_min": 65.4,
            "zona_max": 65.9, "stop_pct": stop, "tp_pct": tp,
            "margem_pct": 5.0, "vol_min": 0.85, "origem": "manual_muse",
            "expira_em": "2999-01-01T00:00:00-03:00"}
    if balcao:
        item["balcao"] = balcao
    planos = z.carregar_planos_exec(json.dumps({"planos": [item]}))
    assert len(planos) == 1, planos
    return planos[0]

def test_plano_pinga_geometria_250_150():
    plano = _plano("pinga")
    assert plano["balcao"] == "pinga"
    assert plano["alvo_liquido_usd"] == 2.50
    assert plano["risco_liquido_max_usd"] == 1.50
    # tp1,1 stop0,5 custo0,10: RRliq=1,0/0,6=1,67 passa
    ok, mot, rr = z.avaliar_plano(plano, 65.7, 1.0, 0.005, 0.10)
    assert ok and abs(rr - 1.6667) < 0.001, mot
    # stop no ruido <0,5: sem geometria nao pinga
    ok, mot, _ = z.avaliar_plano(_plano("pinga", stop=0.4), 65.7, 1.0, 0.005, 0.10)
    assert not ok and "geometria" in mot
    # tp curto demais p/ RR 1,67 barra
    ok, mot, _ = z.avaliar_plano(_plano("pinga", tp=0.74), 65.7, 1.0, 0.005, 0.10)
    assert not ok and "1,67" in mot

def test_plano_grande_rr_segue_18():
    plano = _plano("grande", tp=1.1, stop=0.5)
    ok, mot, rr = z.avaliar_plano(plano, 65.7, 1.0, 0.005, 0.10)
    assert not ok and "1,8" in mot

def test_calculo_pinga_liquido_250_risco_150():
    # geometria: stop0,5 custo0,10 lev2 risco1,50 -> margem125 notional250
    margem, tp, rr = z.geometria_pinga(0.5, 0.10)
    assert margem == 125.0 and abs(tp - 1.1) < 1e-9
    assert abs(rr - 2.50 / 1.50) < 1e-9
    assert abs(z.pnl_liquido_estimado(250.0, tp, 0.10) - 2.50) < 1e-9
    assert abs(z.pnl_liquido_estimado(250.0, -0.5, 0.10) + 1.50) < 1e-9
    assert z.geometria_pinga(0.49, 0.10) is None  # stop no ruido
    assert z.deve_fechar_pinga(2.50) and not z.deve_fechar_pinga(2.49)

def test_bot_pinga_tp_ligado():
    src = (ROOT / "bot_telegram_loop.py").read_text()
    assert '"PINGA_TP"' in src and "entrada_balcao" in src
    assert "alvo_liquido_usd" in src

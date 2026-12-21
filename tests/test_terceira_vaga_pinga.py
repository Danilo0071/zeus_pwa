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

def _fn_bot(nome):
    tree = ast.parse((ROOT / "bot_telegram_loop.py").read_text())
    node = [n for n in tree.body if isinstance(n, ast.FunctionDef)
            and n.name == nome][0]
    ns = {}
    exec(compile(ast.Module(body=[node], type_ignores=[]), nome, "exec"), ns)
    return ns[nome]

def test_pinga_sem_escada_so_alvo_ou_stop():
    f = _fn_bot("_decidir_saida_pinga")
    # Casos LINK 21/12: pico +0,92/+0,3779 e recuo p/ +0,56/+0,1478
    # NAO fecham mais no meio (escada degrau zero cortava e taxa comia)
    for pnl in (0.92, 0.56, 0.3779, 0.1478, 0.0, -1.49):
        assert f(pnl, -1.50, 2.50) is None, pnl
    assert f(2.50, -1.50, 2.50) == "PINGA_TP"
    assert f(2.49, -1.50, 2.50) is None
    assert f(-1.50, -1.50, 2.50) == "STOP_LOSS"
    assert f(-1.51, -1.50, 2.50) == "STOP_LOSS"

def test_vigilia_pinga_nao_aplica_escada_be_parcial():
    src = (ROOT / "bot_telegram_loop.py").read_text()
    assert '_pinga = est.get(_k("entrada_balcao", simbolo)) == "pinga"' in src
    assert "stop_novo, ult_novo = _stop_inicial, 0" in src
    assert "not _pinga and BE_GATILHO_USDT" in src
    assert "if not _pinga and _parcial_devida" in src
    assert "codigo = _decidir_saida_pinga(pnl, stop_novo, _alvo_pinga)" in src
    # grande inalterado: escada/BE/parcial seguem no caminho nao-pinga
    assert "avaliar_degraus(pnl, stop, ult, passo, folga)" in src
    assert "decidir_saida_degraus(pnl, stop_novo, r_usdt, _buffer_entrega)" in src

def test_dois_pinga_cabem_margem_plano_nao_vira_teto_total():
    # Danilo 21/12 15:43: plano pinga margem_pct=5 (por trade) nao pode
    # virar teto total de 5% e barrar o 2o peixe com o 1o aberto.
    tree = ast.parse((ROOT / "bot_telegram_loop.py").read_text())
    node = [n for n in tree.body if isinstance(n, ast.FunctionDef)
            and n.name == "_motivo_margem_total"][0]
    ns = {"MARGEM_TOTAL_MAX_PCT": 0.20, "MARGEM_MUSE_MAX_PCT": 40.0,
          "LEVERAGE": 2}
    exec(compile(ast.Module(body=[node], type_ignores=[]), "m", "exec"), ns)
    f = ns["_motivo_margem_total"]
    abertas = [{"margem": 107.0}]  # 1o pinga aberto
    # 2o pinga margem ~125: soma 232 < 20% de 4686 = 937, cabe
    assert f(4686.0, 250.0, 1.0, abertas, 5.0) is None
    # teto total 20% segue barrando acima dele
    assert f(4686.0, 2000.0, 1.0, abertas, 5.0) is not None
    # veredito grande 40 segue autorizando acima de 20
    assert f(4686.0, 2000.0, 1.0, abertas, 40.0) is None

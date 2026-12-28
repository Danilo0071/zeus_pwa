import ast, os

SRC = open(os.path.join(os.path.dirname(__file__), "..",
                        "bot_telegram_loop.py")).read()
NS = {"QUICK_TP_CAP_USDT": 0, "BE_GATILHO_USDT": 1.0, "BE_STOP_USDT": 0.4}
for n in ast.parse(SRC).body:
    if isinstance(n, ast.FunctionDef) and n.name in (
            "_buffer_entrega_escada", "decidir_saida_degraus",
            "_stop_cercar_prejuizo", "_stop_protecao_1r"):
        exec(compile(ast.Module([n], []), "bot", "exec"), NS)
    if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == \
            "BUFFER_ENTREGA_ESCADA_PCT":
        exec(compile(ast.Module([n], []), "bot", "exec"), NS)

buf = NS["_buffer_entrega_escada"]
decidir = NS["decidir_saida_degraus"]


def test_buffer_005_notional_xmr():
    # XMR 16/12: notional ~912 -> buffer 0,456 (metade da divergencia 0,90)
    assert abs(buf({"qtd": 2.6, "mark": 350.0, "entrada": 349.0}) - 0.455) < 1e-9
    assert buf({"qtd": -2.6, "mark": 0, "entrada": 350.0}) > 0  # fallback/short
    assert buf({}) == 0.0 and buf(None) == 0.0


def test_gatilho_buffer_trava_lucro():
    # trava +0,40, buffer 0,456: pnl 0,80 ja sai (antes esperava <=0,40)
    assert decidir(0.80, 0.40, 4.0, 0.456) == "STEP_TRAILING_TP"
    assert decidir(0.90, 0.40, 4.0, 0.456) is None
    assert decidir(0.80, 0.40, 4.0) is None  # legado sem buffer intacto


def test_buffer_nao_antecipa_prejuizo():
    # stop -1,83: pnl -1,50 com buffer NAO sai; so pnl<=stop
    assert decidir(-1.50, -1.83, 3.66, 0.456) is None
    assert decidir(-1.83, -1.83, 3.66, 0.456) == "STOP_LOSS"


def test_calibracao_intacta():
    # cerca intacta; trailing regra 2R (28/12): pico <1R sem trava lucro
    assert NS["_stop_cercar_prejuizo"](-1.40, -3.66, 3.66) == -3.66  # cerca so <=-4,80
    assert NS["_stop_protecao_1r"](2.57, 0.40, 14.0) == 0.0
    assert NS["_stop_protecao_1r"](21.0, 0.0, 14.0) == 14.0  # 1,5R trava +1R


def test_pico_persistido_e_evento_no_codigo():
    assert 'pico_pnl=round(pico_pnl, 6)' in SRC          # junto do stop
    assert '_k("pico_pnl", simbolo): 0.0' in SRC          # zera entrada nova
    assert '"pico_pnl": None' in SRC                      # limpa fechamento
    assert '"escada_entrega"' in SRC
    for campo in ("pico_pnl", "trava_stop_usdt", "devolucao_pico_usdt",
                  "divergencia_trava_usdt", "buffer_entrega_usdt"):
        assert campo in SRC

"""Furo plano automatico (Danilo 19/12): auto/sem origem so executa
com ACEITAR arquivado; IGNORAR bloqueia; manual validado passa.
Gates atuais (zona/vol/funding/RR/spread/segunda direcao/anti-churn)
seguem em avaliar_plano/_plano_exec_ciclo, intocados aqui."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "agentes"))
from zeus_plano_validacao import motivo_validacao_plano, plano_manual_validado

AGORA = 1_797_678_000.0
AUTO = {"par": "GALAUSDT", "lado": "BUY", "origem": "auto"}
SEM_ORIGEM = {"par": "GALAUSDT", "lado": "BUY"}
MANUAL = {"par": "GALAUSDT", "lado": "BUY", "origem": "manual"}


def _v(acao, par="GALAUSDT", lado="BUY", idade=60):
    return {"par": par, "lado": lado, "acao": acao, "ts": AGORA - idade}


def test_auto_sem_aceitar_nao_executa():
    assert motivo_validacao_plano(AUTO, [], AGORA)
    assert motivo_validacao_plano(SEM_ORIGEM, None, AGORA)
    assert motivo_validacao_plano(dict(AUTO, origem="auto_replanejado"),
                                  [], AGORA)


def test_auto_com_ignorar_nao_executa():
    m = motivo_validacao_plano(AUTO, [_v("IGNORAR")], AGORA)
    assert m and "IGNORAR" in m
    # IGNORAR mais recente vence ACEITAR anterior
    m = motivo_validacao_plano(
        AUTO, [_v("ACEITAR", idade=600), _v("IGNORAR", idade=60)], AGORA)
    assert m and "IGNORAR" in m


def test_auto_com_aceitar_executa():
    assert motivo_validacao_plano(AUTO, [_v("ACEITAR")], AGORA) is None
    # ACEITAR de outro par/lado ou vencido nao libera
    assert motivo_validacao_plano(
        AUTO, [_v("ACEITAR", par="XMRUSDT")], AGORA)
    assert motivo_validacao_plano(
        AUTO, [_v("ACEITAR", lado="SELL")], AGORA)
    assert motivo_validacao_plano(
        AUTO, [_v("ACEITAR", idade=91 * 60)], AGORA)


def test_manual_validado_executa():
    assert plano_manual_validado(MANUAL)
    assert plano_manual_validado(dict(SEM_ORIGEM, validado_muse=True))
    assert not plano_manual_validado(AUTO)
    assert not plano_manual_validado(SEM_ORIGEM)
    assert motivo_validacao_plano(MANUAL, [], AGORA) is None


def test_bot_liga_a_trava_antes_de_executar():
    bot = (pathlib.Path(__file__).resolve().parents[1]
           / "bot_telegram_loop.py").read_text(encoding="utf-8")
    ciclo = bot[bot.index("def _plano_exec_ciclo"):]
    ciclo = ciclo[:ciclo.index("\ndef analisar_e_operar")]
    assert "motivo_validacao_plano" in ciclo
    assert ciclo.index("motivo_validacao_plano") < ciclo.index(
        "_trade_executar_entrada_aprovada(ctx)")
    assert "_registrar_veredito_plano" in bot

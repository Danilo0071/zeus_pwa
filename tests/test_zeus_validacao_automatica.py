import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from agentes.zeus_validacao_automatica import validar_prova_aprendizado

PROVA_VALIDA = {
    "ok": True,
    "fonte": "r2",
    "id": "LC-20261217-081200-TEST",
    "readback_ok": True,
    "testes": {"passaram": 8, "total": 8},
}


def test_prova_valida_aprova_sozinha():
    r = validar_prova_aprendizado(dict(PROVA_VALIDA))
    assert r["aprovado"] is True and r["sim_automatico"] is True


def test_prova_ausente_bloqueia():
    for prova in (None, {}, "ok"):
        r = validar_prova_aprendizado(prova)
        assert r["aprovado"] is False and r["sim_automatico"] is False


def test_sem_ok_bloqueia():
    p = dict(PROVA_VALIDA, ok=False)
    assert validar_prova_aprendizado(p)["aprovado"] is False


def test_sem_fonte_ou_id_bloqueia():
    assert validar_prova_aprendizado(dict(PROVA_VALIDA, fonte=""))["aprovado"] is False
    assert validar_prova_aprendizado(dict(PROVA_VALIDA, id=""))["aprovado"] is False


def test_sem_readback_bloqueia():
    p = dict(PROVA_VALIDA, readback_ok=False)
    assert validar_prova_aprendizado(p)["aprovado"] is False


def test_teste_falhando_bloqueia():
    p = dict(PROVA_VALIDA, testes={"passaram": 7, "total": 8})
    assert validar_prova_aprendizado(p)["aprovado"] is False


def test_app_py_nunca_automatico():
    p = dict(PROVA_VALIDA, toca_app_py=True)
    r = validar_prova_aprendizado(p)
    assert r["aprovado"] is False
    assert any("toca_app_py" in m for m in r["motivos"])


def test_cercas_bloqueiam():
    for cerca in ("toca_trader", "segredo", "gasto", "sai_demo",
                  "mexe_kill_switch", "mexe_teto_perda", "ilicito",
                  "executa_codigo_baixado"):
        p = dict(PROVA_VALIDA, **{cerca: True})
        assert validar_prova_aprendizado(p)["aprovado"] is False, cerca


def test_escopo_fora_bloqueia():
    r = validar_prova_aprendizado(dict(PROVA_VALIDA), escopo="trader")
    assert r["aprovado"] is False

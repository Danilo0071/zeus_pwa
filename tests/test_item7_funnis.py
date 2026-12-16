# -*- coding: utf-8 -*-
"""Item 7: funis genericos nao gravam memoria/licoes.json."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "agentes"))

from agentes import zeus_b2_regra as regra
from agentes import zeus_memoria_camadas as camadas
from agentes import zeus_adaptadores_licoes as adapt

CHAVE = "memoria/licoes.json"
VAL = {"origem": "Danilo:SIM", "resultado": "aplicada"}
ARGS = ("problema x", "causa x", "solucao x", "regra x", VAL)


def test_pode_gravar_recusa_generico_e_aceita_canonico():
    regra.resetar_estado()
    ok, motivo = regra.pode_gravar(CHAVE, tamanho_bytes=10)
    assert not ok and "item 7" in motivo
    with regra.escrita_canonica_licoes():
        ok, _ = regra.pode_gravar(CHAVE, tamanho_bytes=10)
        assert ok
    ok, _ = regra.pode_gravar(CHAVE, tamanho_bytes=10)
    assert not ok
    # leitura continua permitida (allowlist)
    assert regra.pode_baixar(CHAVE)[0]


def test_camadas_ausente_ilegivel_zero_puts():
    for get in (
        lambda c: (_ for _ in ()).throw(FileNotFoundError(c)),
        lambda c: b"{ilegivel",
        lambda c: b"[]",
    ):
        puts = []
        r = camadas.registrar_licao_validada(
            get, lambda c, d: puts.append(c), *ARGS)
        assert r is None and puts == []


def test_adaptador_canonico_marca_contexto():
    vistos = []

    def salvar(chave, obj):
        vistos.append(regra.escrita_canonica_licoes_ativa())
        return True

    adaptadores = adapt.criar_adaptadores(
        lambda c: (_ for _ in ()).throw(FileNotFoundError(c)), salvar)
    adaptadores["b2_put"](CHAVE, b"[]")
    assert vistos == [True]
    assert not regra.escrita_canonica_licoes_ativa()


def test_funis_tem_guarda_dura():
    raiz = os.path.join(os.path.dirname(__file__), "..")
    bot = open(os.path.join(raiz, "bot_telegram_loop.py"),
               encoding="utf-8").read()
    app = open(os.path.join(raiz, "app.py"), encoding="utf-8").read()
    mon = open(os.path.join(raiz, "monitor_ao_vivo.py"),
               encoding="utf-8").read()
    assert '[Item7] RECUSADO memoria/licoes.json' in bot
    assert "escrita_canonica_licoes_ativa" in bot
    assert "Recusado (item 7): memoria/licoes.json" in app
    assert '[Item7] RECUSADO memoria/licoes.json' in mon
    acoes = open(os.path.join(raiz, "zeus_acoes.py"),
                 encoding="utf-8").read()
    assert "item 7: memoria/licoes.json so pelo escritor canonico" in acoes


def test_monitor_put_recusa_sem_rede():
    raiz = os.path.join(os.path.dirname(__file__), "..")
    sys.path.insert(0, raiz)
    import types
    sys.modules.setdefault("zeus_monitor_ao_vivo", types.ModuleType("zeus_monitor_ao_vivo"))
    sys.modules.setdefault("zeus_r2_espelho", types.ModuleType("zeus_r2_espelho"))
    import monitor_ao_vivo as mon
    cliente = mon.ClienteB2.__new__(mon.ClienteB2)
    assert cliente.put(CHAVE, []) is False

# -*- coding: utf-8 -*-
"""Provas da rodada 22 (furos do Toqi na PR #573).

1. ID renovado no turno digitado (nao so no STT final).
2. Claim atomico do estado: requisicoes concorrentes com o mesmo ID nao
   duplicam trabalho.
3. Trabalho ja iniciado que estoura o timeout e marcado como morto; o
   resultado tardio e descartado e nenhuma ferramenta continua depois.
"""
import re
import sys
import threading
import time
from pathlib import Path

R = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(R / "agentes"))

import zeus_app_servidor as srv


def test_id_renovado_em_turno_digitado():
    js = (R / "zeus-app-fix.js").read_text(encoding="utf-8", errors="ignore")
    m = re.search(r"function conversaServidor\([^)]*\)\{(.*?)\n  \}", js, re.S)
    assert m, "conversaServidor nao encontrado"
    corpo = m.group(1)
    assert "zeusResetInteractionId()" in corpo, corpo
    assert "var iid=zeusInteractionId()" not in corpo
    # STT final continua renovando
    assert "final?zeusResetInteractionId():zeusInteractionId()" in js


def test_requisicoes_concorrentes_mesmo_id_nao_duplicam(monkeypatch):
    iid = "r22-concorrente-" + str(time.time_ns())
    chamadas = []
    liberar = threading.Event()

    def lento(*a, **k):
        chamadas.append(a)
        liberar.wait(1.0)
        return {"resposta": "ok", "acao": "x"}

    monkeypatch.setattr(srv, "_entender_e_executar_impl", lento)
    monkeypatch.setattr(srv, "_entendimento_timeout_s", lambda: 2.0)

    resultados = []
    barreira = threading.Barrier(2)

    def tarefa():
        barreira.wait()
        resultados.append(srv.entender_e_executar("oi", interaction_id=iid))

    t1 = threading.Thread(target=tarefa)
    t2 = threading.Thread(target=tarefa)
    t1.start(); t2.start()
    time.sleep(0.15)
    liberar.set()
    t1.join(2.0); t2.join(2.0)
    assert len(chamadas) == 1, chamadas
    acoes = sorted(str(r.get("acao")) for r in resultados)
    assert acoes.count("pendente") == 1, acoes
    assert "x" in acoes, acoes


def test_resultado_tardio_descartado_e_pedido_morto(monkeypatch):
    iid = "r22-tardio-" + str(time.time_ns())

    def lento(*a, **k):
        time.sleep(0.4)
        return {"resposta": "resposta tardia", "acao": "ok"}

    monkeypatch.setattr(srv, "_entender_e_executar_impl", lento)
    monkeypatch.setattr(srv, "_entendimento_timeout_s", lambda: 0.1)

    r1 = srv.entender_e_executar("oi", interaction_id=iid)
    assert r1["acao"] == "timeout"
    time.sleep(0.5)  # deixa o trabalho terminar depois do timeout
    st = srv._ENTENDIMENTO_ESTADOS.get(iid)
    assert st is not None
    assert st.get("morto") is True and st.get("cancelado") is True
    assert st.get("resultado_tardio_descartado") is True
    assert st["resultado"]["acao"] == "timeout"
    # nova chamada com o mesmo ID recebe o timeout armazenado, nao o tardio
    r2 = srv.entender_e_executar("oi", interaction_id=iid)
    assert r2["acao"] == "timeout"
    assert "tardia" not in str(r2)


def test_ferramenta_nao_roda_depois_do_timeout(monkeypatch):
    iid = "r22-morta-" + str(time.time_ns())
    with srv._ENTENDIMENTO_ESTADOS_LOCK:
        srv._ENTENDIMENTO_ESTADOS[iid] = {
            "iid": iid, "status": "timeout", "deadline": time.monotonic(),
            "criado": time.monotonic(), "resultado": None, "future": None,
            "morto": True, "cancelado": True,
            "resultado_tardio_descartado": True}
    vistas = []
    monkeypatch.setattr(srv, "interpretar_sentido",
                        lambda *a, **k: vistas.append("interpretar") or
                        {"intencao": "hora", "entidades": {}, "plano": []})
    r = srv._entender_e_executar_impl("que horas sao", interaction_id=iid,
                                      deadline=time.monotonic() - 1)
    assert r["acao"] == "timeout"
    assert vistas == []


def test_claim_atomico_estado_obter():
    # estado morto/cancelado nao e apagado antes de 60s
    iid = "r22-obter-" + str(time.time_ns())
    with srv._ENTENDIMENTO_ESTADOS_LOCK:
        srv._ENTENDIMENTO_ESTADOS[iid] = {
            "iid": iid, "status": "morto", "criado": time.monotonic(),
            "resultado": {"resposta": "x", "acao": "timeout"}}
    st = srv._entendimento_estado_obter(iid)
    assert st is not None and st["status"] == "morto"

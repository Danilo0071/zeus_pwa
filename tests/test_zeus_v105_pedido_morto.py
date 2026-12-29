# -*- coding: utf-8 -*-
"""Provas da rodada 23 (pedido morto recursivo).

1. deadline no futuro retorna False sem estourar.
2. deadline no passado retorna True, marca morto, e chamada posterior
   com deadline=None tambem retorna True.
3. iid fora do dicionario com deadline no passado retorna True sem KeyError.
4. depois do vencimento, guard roda antes e ferramenta simulada nao executa efeito.
"""
import sys
import time
from pathlib import Path

R = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(R / "agentes"))

import zeus_app_servidor as srv


def test_pedido_morto_deadline_futuro_retorna_false():
    iid = "r23-futuro-" + str(time.time_ns())
    fut = time.monotonic() + 10.0
    assert srv._entendimento_pedido_morto(iid, fut) is False


def test_pedido_morto_deadline_passado_marca_e_persiste():
    iid = "r23-passado-" + str(time.time_ns())
    with srv._ENTENDIMENTO_ESTADOS_LOCK:
        srv._ENTENDIMENTO_ESTADOS[iid] = {
            "iid": iid, "status": "pendente", "morto": False,
            "cancelado": False, "criado": time.monotonic()}
    passado = time.monotonic() - 1.0
    assert srv._entendimento_pedido_morto(iid, passado) is True
    st = srv._ENTENDIMENTO_ESTADOS.get(iid)
    assert st is not None
    assert st.get("morto") is True and st.get("cancelado") is True
    # segunda chamada sem deadline continua True
    assert srv._entendimento_pedido_morto(iid) is True


def test_pedido_morto_iid_ausente_deadline_passado():
    iid = "r23-ausente-" + str(time.time_ns())
    # garante ausencia
    with srv._ENTENDIMENTO_ESTADOS_LOCK:
        srv._ENTENDIMENTO_ESTADOS.pop(iid, None)
        srv._ENTENDIMENTO_MORTOS.discard(iid)
    passado = time.monotonic() - 1.0
    assert srv._entendimento_pedido_morto(iid, passado) is True
    # nao levantou KeyError; proxima chamada tambem True
    assert srv._entendimento_pedido_morto(iid) is True


def test_ferramenta_nao_executa_efeito_apos_vencimento():
    iid = "r23-guarda-" + str(time.time_ns())
    passado = time.monotonic() - 1.0
    efeitos = []
    if not srv._entendimento_pedido_morto(iid, passado):
        efeitos.append("executou")
    assert efeitos == []

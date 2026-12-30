# -*- coding: utf-8 -*-
"""Provas da rodada 24 (destino/negacao + tombstone TTL)."""
import os, sys, time
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "agentes"))

from agentes import zeus_codespace as zc
from agentes.zeus_navegador_agente import interpretar_pedido
import zeus_app_servidor as srv


def test_destino_bing_em_pesquisa_ambigua():
    plano = interpretar_pedido("pesquisa se o GitHub está fora do ar no Bing")
    assert plano is not None
    assert plano.get("site") == "bing"


def test_nao_entra_no_github_nenhuma_tarefa():
    assert interpretar_pedido("não entra no GitHub") is None
    assert zc.interceptar_app("não entra no GitHub") is None


def test_citacao_nenhuma_tarefa():
    assert interpretar_pedido("ele falou 'entra no GitHub'") is None
    assert zc.interceptar_app("ele falou 'entra no GitHub'") is None


def test_pedido_normal_continua_funcionando():
    plano = interpretar_pedido("entra no GitHub e busca zeus_pwa")
    assert plano is not None
    assert plano.get("site") == "github"
    assert plano.get("consulta") == "zeus_pwa"


def test_tombstone_ciclo_vida_entra_e_sai():
    iid = "r24-tombstone-" + str(time.time_ns())
    with srv._ENTENDIMENTO_ESTADOS_LOCK:
        srv._ENTENDIMENTO_ESTADOS.pop(iid, None)
        srv._ENTENDIMENTO_MORTOS.discard(iid)
    passado = time.monotonic() - 1.0
    assert srv._entendimento_pedido_morto(iid, passado) is True
    assert iid in srv._ENTENDIMENTO_MORTOS
    srv._entendimento_limpar_mortos(ttl=0)
    assert iid not in srv._ENTENDIMENTO_MORTOS
    assert srv._entendimento_pedido_morto(iid) is False


def test_procure_frase_citada_nao_vira_destino():
    plano = interpretar_pedido("procure a frase 'entra no GitHub'")
    assert plano is not None
    assert plano.get("site") is None
    assert plano.get("consulta") == "entra no github"
    assert zc.interceptar_app("procure a frase 'entra no GitHub'") is None


def test_procure_citado_no_google_destino_google():
    plano = interpretar_pedido("procure 'entra no GitHub' no Google")
    assert plano is not None
    assert plano.get("site") == "google"
    assert plano.get("consulta") == "entra no github"

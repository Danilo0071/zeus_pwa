# -*- coding: utf-8 -*-
"""Prova R57 (Toqi, 2027-01-01): dedupe antes do limite; contagem invalida e erro."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "agentes"))

import zeus_ponte_muse as ponte


class GHFake:
    def __init__(self):
        self.escritos = []

    def enviar_texto(self, path, conteudo, mensagem):
        self.escritos.append(path)
        return {"ok": True, "erro": None}


def _limpar_registro():
    ponte._REGISTRO_ENVIADOS.clear()


def test_retry_identico_devolve_job_existente_mesmo_com_fila_cheia():
    _limpar_registro()
    gh = GHFake()
    r1 = ponte.escalar_para_muse(
        gh, "mesma coisa", "outro", "app", "chat-1",
        pendentes_atuais=0, chave="k-r57", agora=1000.0)
    assert r1["ok"] and r1["duplicado"] is False
    r2 = ponte.escalar_para_muse(
        gh, "mesma coisa", "outro", "app", "chat-1",
        pendentes_atuais=5, chave="k-r57", agora=1010.0)
    assert r2["ok"] is True
    assert r2["duplicado"] is True
    assert r2["job_id"] == r1["job_id"]
    assert len(gh.escritos) == 1  # nao escreveu segundo arquivo


def test_fila_cheia_ainda_recusa_job_novo():
    _limpar_registro()
    gh = GHFake()
    r = ponte.escalar_para_muse(
        gh, "pedido novo", "outro", "app", "chat-2",
        pendentes_atuais=5, chave="k-r57-b", agora=1000.0)
    assert r["ok"] is False and "fila cheia" in r["erro"]
    assert gh.escritos == []


def test_contagem_invalida_e_erro_nao_zero():
    _limpar_registro()
    gh = GHFake()
    r = ponte.escalar_para_muse(
        gh, "pedido", "outro", "app", "chat-3",
        pendentes_atuais="muitos", chave="k-r57-c", agora=1000.0)
    assert r["ok"] is False and "invalido" in r["erro"]
    assert gh.escritos == []

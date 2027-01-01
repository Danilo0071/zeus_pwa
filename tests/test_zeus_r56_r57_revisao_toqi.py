# -*- coding: utf-8 -*-
"""Provas R56 e R57 da revisao do Toqi (2027-01-01).

R56: mencao de site nao e destino; URL citada nao vira destino.
R57: dedupe antes do limite de fila; contagem invalida e erro, nao zero.
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "agentes"))

from agentes.zeus_navegador_agente import interpretar_pedido
import zeus_ponte_muse as ponte


# ---------------------------------------------------------------- R56


def test_pergunta_sobre_site_nao_vira_tarefa_de_navegador():
    # era o furo: site=gmail fazia o app interceptar uma pergunta comum
    assert interpretar_pedido("verifica se o Gmail está fora do ar") is None
    assert interpretar_pedido("confere o instagram hoje") is None


def test_comando_curto_de_abrir_continua_sendo_destino():
    plano = interpretar_pedido("abre o youtube")
    assert plano and plano["site"] == "youtube"
    assert plano["url_inicial"] == "https://www.youtube.com"


def test_url_citada_e_consulta_nao_destino():
    plano = interpretar_pedido('procure a frase "https://github.com"')
    assert plano is not None
    assert plano["site"] is None
    assert plano["url_inicial"].startswith("https://duckduckgo.com/?q=")


def test_destino_explicito_segue_valendo():
    plano = interpretar_pedido("entra no GitHub e busca zeus_pwa")
    assert plano["site"] == "github"
    assert plano["consulta"] == "zeus_pwa"


# ---------------------------------------------------------------- R57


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

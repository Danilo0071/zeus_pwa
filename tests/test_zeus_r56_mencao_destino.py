# -*- coding: utf-8 -*-
"""Prova R56 (Toqi, 2027-01-01): mencao de site nao e destino; URL citada e consulta."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "agentes"))

from agentes.zeus_navegador_agente import interpretar_pedido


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

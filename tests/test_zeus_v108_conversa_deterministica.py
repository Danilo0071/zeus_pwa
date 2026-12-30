# -*- coding: utf-8 -*-
"""v108: /conversa servidor restaura o deterministico do app.py.

Regressao (Danilo 30/12): temperatura Ipatinga nao sabia/buscava,
demora, sem fluidez. Causa: servidor nao interceptava clima atual
(zeus_clima), calculadora/relogio, dark web leitura, seguranca de
rede nem busca+link; tudo pagava memoria+LLM interpretacao e, se a
LLM devolvia conversa, busca web serial + segunda LLM.
Aqui: dublês contam LLM/busca — deterministico tem que ser 0/0.
"""
import json
import sys
from pathlib import Path

R = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(R / "agentes"))
sys.path.insert(0, str(R))

import zeus_app_servidor as srv  # noqa: E402
import agentes.zeus_clima as zc  # noqa: E402
import agentes.zeus_darkweb as dw  # noqa: E402
import agentes.zeus_seguranca as seg  # noqa: E402
import agentes.zeus_codespace as zcomp  # noqa: E402


def _preparar(monkeypatch):
    cont = {"llm": 0, "busca": 0}

    def llm(prompt, tokens=120):
        cont["llm"] += 1
        return json.dumps({"intencao": "conversa", "confianca": 0.9,
                           "entidades": {}}), ""

    monkeypatch.setattr(srv, "_llm_diag", llm)
    monkeypatch.setattr(srv, "_buscar_web_diag",
                        lambda q: (cont.__setitem__("busca", cont["busca"] + 1),
                                   ("", "sem rede"))[1])
    monkeypatch.setattr(srv, "_memoria_ler", lambda c: None)
    monkeypatch.setattr(srv, "_memoria_salvar", lambda c, o: False)
    monkeypatch.setattr(zc, "consultar", lambda cidade=None, lat=None, lon=None: {
        "cidade": "Ipatinga, MG", "temperatura": 29.4, "sensacao": 31.2,
        "umidade": 55, "codigo": 1, "vento": 8.0,
        "hora": "2026-12-30T09:40"})
    zc._CACHE.clear()
    monkeypatch.setattr(srv, "_http_get_json", lambda url, timeout=8: (
        {"results": [{"name": "Ipatinga", "latitude": -19.4683,
                      "longitude": -42.5367}]}
        if "geocoding" in url else
        {"daily": {"temperature_2m_max": [31.0, 30.0],
                   "temperature_2m_min": [21.0, 20.0],
                   "precipitation_probability_max": [10, 60],
                   "weather_code": [1, 61]}}))
    monkeypatch.setattr(dw, "buscar_darkweb", lambda termo, limite=5, **k: {
        "ok": True, "termo": termo, "resultados": []})
    monkeypatch.setattr(dw, "formatar_resultados_busca",
                        lambda r: "1. Exemplo — http://exemplo.onion/")
    monkeypatch.setattr(dw, "abrir_pagina",
                        lambda destino, **k: {"ok": True, "texto": "lido"})
    monkeypatch.setattr(dw, "formatar_pagina_aberta",
                        lambda r, rodape=True: "Exemplo: lido")
    # arquitetura: cerebro enfileira, computador executa (duble da fila)
    fila = []
    cont["fila"] = fila
    monkeypatch.setattr(zcomp, "pedir_ferramenta_computador",
                        lambda texto, ferramenta, extra=None, origem="app":
                        (fila.append((ferramenta, extra, origem)),
                         {"ok": True, "job_id": "ZC-TESTE",
                          "resposta": "Mandei pro meu computador executar "
                                      "(pedido ZC-TESTE)."})[1])
    monkeypatch.setattr(srv, "_web_gratis_resultados", lambda q, maximo=5: [
        {"titulo": "Bitcoin hoje", "url": "https://exemplo.com/btc",
         "trecho": "preco atual", "fonte": "exemplo.com"}])
    return cont


def test_temperatura_ipatinga_agora_sem_llm_nem_busca(monkeypatch):
    cont = _preparar(monkeypatch)
    r = srv.entender_e_executar("qual a temperatura em Ipatinga agora?", {})
    assert r["acao"] == "clima" and "29,4" in r["resposta"]
    assert cont["llm"] == 0 and cont["busca"] == 0


def test_clima_amanha_e_sensacao_sem_llm(monkeypatch):
    cont = _preparar(monkeypatch)
    r = srv.entender_e_executar("vai chover amanha em Ipatinga?", {})
    assert r["acao"] == "clima" and "Amanha" in r["resposta"]
    r = srv.entender_e_executar("ta quente hoje?", {})
    assert r["acao"] == "clima"
    assert cont["llm"] == 0


def test_calculadora_e_relogio_sem_llm(monkeypatch):
    cont = _preparar(monkeypatch)
    r = srv.entender_e_executar("quanto e 15% de 200?", {})
    assert r["resposta"] == "15% de 200 = 30."
    assert srv._atalho_v104("quanto e 15% de 200?", {})["resposta"] == \
        "15% de 200 = 30."
    r = srv.entender_e_executar("que horas sao?", {})
    assert "Agora são" in r["resposta"]
    assert cont["llm"] == 0 and cont["busca"] == 0


def test_temperatura_tecnica_nao_vira_clima(monkeypatch):
    _preparar(monkeypatch)
    assert srv._deterministico_v108("qual a temperatura do processador?") is None


def test_darkweb_leitura_sem_llm(monkeypatch):
    cont = _preparar(monkeypatch)
    r = srv.entender_e_executar("busca na dark web sobre privacidade", {})
    assert r["acao"] == "darkweb_buscar" and r["fonte"] == "computador"
    r = srv.entender_e_executar("abre esse site http://exemplo.onion/", {})
    assert r["acao"] == "darkweb_abrir"
    # enfileirou pro computador (origem valida da ponte), nao executou aqui
    assert [f[0] for f in cont["fila"]] == ["darkweb_buscar", "darkweb_abrir"]
    assert all(f[2] == "app" for f in cont["fila"])
    assert cont["llm"] == 0


def test_seguranca_rede_gate_do_modulo(monkeypatch):
    cont = _preparar(monkeypatch)
    r = srv.entender_e_executar(
        "varre minha rede e procura vulnerabilidade no meu servidor "
        "192.168.0.10", {})
    assert r["acao"] == "seguranca_rede"  # IP privado: diagnostico dele
    r = srv.entender_e_executar(
        "escaneia as portas do servidor exemplo.com", {})
    assert r["acao"] == "seguranca_rede"
    assert "autorizado" in r["resposta"]  # sem "meu/autorizado": nao roda
    assert cont["fila"] == []  # gate barrou antes de enfileirar
    r = srv.entender_e_executar(
        "escaneia as portas do meu servidor exemplo.com autorizado", {})
    assert r["acao"] == "seguranca_rede" and r["fonte"] == "computador"
    assert cont["fila"][0][0] == "seguranca_rede"
    assert cont["llm"] == 0


def test_busca_web_com_link_sem_llm(monkeypatch):
    cont = _preparar(monkeypatch)
    r = srv.entender_e_executar(
        "busca na web o preco do bitcoin e me manda o link", {})
    assert r["acao"] == "busca_link"
    assert "https://exemplo.com/btc" in r["resposta"]
    assert cont["llm"] == 0 and cont["busca"] == 0


def test_persona_quem_danilo_e_impactante_sem_web(monkeypatch):
    cont = _preparar(monkeypatch)
    r = srv.entender_e_executar("quem sou eu, zeus?", {})
    assert r["acao"] == "identidade_danilo"
    assert "meu criador" in r["resposta"] and "Ipatinga" in r["resposta"]
    r = srv.entender_e_executar("e ai zeus, como voce ta?", {})
    assert r["acao"] == "conversa"
    assert cont["llm"] == 0 and cont["busca"] == 0


def test_computador_executa_ferramenta_e_devolve_resumo(monkeypatch):
    _preparar(monkeypatch)
    # lado computador (daemon): darkweb/seguranca executam LA
    r = zcomp.executar_tarefa({"ferramenta": "darkweb_buscar",
                            "termo": "privacidade"})
    assert r["status"] == "ok" and ".onion" in r["resumo"]
    _orig = seg.responder
    monkeypatch.setattr(seg, "responder", lambda texto, **k: _orig(
        texto, runner=lambda cmd, timeout=90: (True, "22/tcp open ssh")))
    r = zcomp.executar_tarefa({"ferramenta": "seguranca_rede",
                            "consulta": "escaneia meu servidor "
                                        "exemplo.com autorizado"})
    assert r["status"] == "ok" and r["resumo"]

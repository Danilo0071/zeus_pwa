# -*- coding: utf-8 -*-
"""Item 5: getter B2 puro na rota somente leitura.

Prova: (1) b2_baixar_puro do bot so chama _b2_tentar_b2 com
r2_ausente=False/usar_cache=False — nunca _b2_tentar_r2 nem cura;
(2) AutonomiaGitHub usa o getter puro e, sem ele, fail-closed
sem fallback p/ b2_baixar comum (sentinela que explode se chamado).
Sem rede, sem gravar, sem segredo.
"""
import ast
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

EC72 = "LC-20261216-000309-EC72"
RAIZ = os.path.join(os.path.dirname(__file__), "..")


def _extrair_bot(nome):
    fonte = open(os.path.join(RAIZ, "bot_telegram_loop.py"),
                 encoding="utf-8").read()
    arvore = ast.parse(fonte)
    for no in arvore.body:
        if isinstance(no, ast.FunctionDef) and no.name == nome:
            return ast.get_source_segment(fonte, no)
    raise AssertionError(nome + " nao achado no bot")


def test_getter_puro_so_b2_sem_cura_sem_cache():
    chamadas = []

    def _b2_tentar_b2(nome, usar_cache=False, r2_ausente=False):
        chamadas.append((nome, usar_cache, r2_ausente))
        return "ok", {"licoes": []}

    def _explode(*a, **k):
        raise AssertionError("getter puro tocou R2/cura: %r %r" % (a, k))

    ns = {"_b2_tentar_b2": _b2_tentar_b2, "_b2_tentar_r2": _explode,
          "log": lambda *a, **k: None}
    exec(_extrair_bot("b2_baixar_puro"), ns)
    assert ns["b2_baixar_puro"]("memoria/licoes.json") == {"licoes": []}
    # r2_ausente=False = sem cura; usar_cache=False = sem cache R2.
    assert chamadas == [("memoria/licoes.json", False, False)], chamadas


def test_getter_puro_ausente_vira_none():
    ns = {"_b2_tentar_b2": lambda *a, **k: ("ausente", None),
          "log": lambda *a, **k: None}
    exec(_extrair_bot("b2_baixar_puro"), ns)
    assert ns["b2_baixar_puro"]("memoria/licoes.json") is None


def test_bot_injeta_getter_puro_na_autonomia():
    fonte = open(os.path.join(RAIZ, "bot_telegram_loop.py"),
                 encoding="utf-8").read()
    assert "b2_baixar_puro=b2_baixar_puro" in fonte


def _autonomia(**kw):
    from agentes.zeus_github_autonomia import AutonomiaGitHub

    class Cliente:
        configurado = False

    return AutonomiaGitHub({}, cliente=Cliente(), **kw)


def test_sem_getter_puro_fail_closed_sem_fallback():
    def b2_baixar_comum(chave):
        raise AssertionError("fallback p/ b2_baixar comum proibido")

    auto = _autonomia(b2_baixar=b2_baixar_comum,
                      b2_salvar=lambda *a: True)
    r = auto.verificar_licao_somente_leitura(EC72)
    assert r["ok"] is False and r["gravacoes_tentadas"] == 0, r
    assert r["erro"] == "handler_indisponivel", r


def test_com_getter_puro_usa_so_ele():
    usos = []

    def puro(chave):
        usos.append(chave)
        return {"licoes": []}

    def comum(chave):
        raise AssertionError("b2_baixar comum nao pode ser usado")

    auto = _autonomia(b2_baixar=comum, b2_baixar_puro=puro,
                      b2_listar=lambda prefixo: [
                          {"fileName": "memoria/licoes.json"}])
    r = auto.verificar_licao_somente_leitura(EC72)
    assert usos == ["memoria/licoes.json"], usos
    assert r["gravacoes_tentadas"] == 0, r
    # R2 real nao configurado no teste: parcial honesto, nunca ok.
    assert r["ok"] is False, r

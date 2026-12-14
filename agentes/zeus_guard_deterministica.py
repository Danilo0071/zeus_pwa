"""Guarda fina sobre o handler real de persistência de lições.

Não implementa armazenamento próprio: delega ao handler existente, que usa
os adaptadores B2/R2 injetados e só retorna ok=True após releitura por ID.
"""
from __future__ import annotations

from typing import Any, Callable

from agentes.zeus_handler_persistencia import (
    LICAO_PERSISTENCIA,
    handler_registrar_licao,
)

_CAMPOS = (
    "problema",
    "causa_raiz",
    "solucao_aplicada",
    "regra_preventiva",
    "origem",
    "resultado",
)
_FONTES_REAIS = {"b2", "r2"}


def _falha(resultado: Any, erro: str) -> dict[str, Any]:
    saida = dict(resultado) if isinstance(resultado, dict) else {}
    saida.update(ok=False, erro=erro)
    saida.setdefault("id", None)
    saida.setdefault("fonte", None)
    saida.setdefault("licao", None)
    return saida


def registrar_licao_com_guarda(
    b2_baixar: Callable[[str], Any],
    b2_salvar: Callable[[str, Any], Any],
    b2_listar: Callable[[str], Any] | None = None,
    *,
    problema: str | None = None,
    causa_raiz: str | None = None,
    solucao_aplicada: str | None = None,
    regra_preventiva: str | None = None,
    origem: str | None = None,
    resultado: str | None = None,
    espelho: Any = None,
    getenv: Callable[[str], str | None] | None = None,
) -> dict[str, Any]:
    """Usa o contrato real; qualquer ausência de prova termina em ok=False.

    ``fonte`` e ``id`` são resultados do handler, nunca entradas inventadas.
    A prova de gravação e releitura por ID é feita pelo handler real; este
    wrapper valida o contrato de retorno sem fazer uma leitura paralela.
    """
    try:
        prova = handler_registrar_licao(
            b2_baixar,
            b2_salvar,
            b2_listar,
            problema=problema,
            causa_raiz=causa_raiz,
            solucao_aplicada=solucao_aplicada,
            regra_preventiva=regra_preventiva,
            origem=origem,
            resultado=resultado,
            espelho=espelho,
            getenv=getenv,
        )
    except Exception as exc:
        return _falha(None, "handler real levantou: %s" % exc)

    if not isinstance(prova, dict):
        return _falha(prova, "handler real não retornou uma prova válida")
    if prova.get("ok") is not True:
        # Preserve o erro específico do handler (ex.: recusa R2 ou divergência).
        if prova.get("ok") is False:
            return prova
        return _falha(prova, "handler real não confirmou a persistência")

    licao = prova.get("licao")
    licao_id = prova.get("id")
    fonte = prova.get("fonte")
    if not licao_id or fonte not in _FONTES_REAIS or not isinstance(licao, dict):
        return _falha(prova, "prova sem id, fonte real ou lição relida")
    if licao.get("id") != licao_id:
        return _falha(prova, "id da lição diverge do id relido")

    esperados = {
        campo: (valor if valor is not None else LICAO_PERSISTENCIA[campo])
        for campo, valor in (
            ("problema", problema),
            ("causa_raiz", causa_raiz),
            ("solucao_aplicada", solucao_aplicada),
            ("regra_preventiva", regra_preventiva),
            ("origem", origem),
            ("resultado", resultado),
        )
    }
    divergentes = [campo for campo in _CAMPOS if licao.get(campo) != esperados[campo]]
    if divergentes:
        return _falha(prova, "lição relida divergiu: %s" % ", ".join(divergentes))
    if not licao.get("data"):
        return _falha(prova, "lição relida sem data")
    return prova


def formatar_prova(resultado: dict[str, Any] | None) -> str:
    """Resumo sem conteúdo da lição nem dados sensíveis."""
    resultado = resultado or {}
    if resultado.get("ok") is True:
        return "ok=True fonte=%s id=%s" % (
            resultado.get("fonte"), resultado.get("id"))
    return "ok=False erro=%s" % (resultado.get("erro") or "sem detalhe")

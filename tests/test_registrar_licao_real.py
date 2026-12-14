# -*- coding: utf-8 -*-
"""Testes para o handler ``executar_registro`` que utiliza a implementação
real de ``registrar_licao_real``.

Os testes criam adaptadores em memória que simulam o backend B2. O primeiro
caso verifica o fluxo bem‑sucedido (ok=True) e o segundo força uma falha
na leitura para garantir que ``ok`` seja ``False`` quando a persistência não
consegue validar o conteúdo gravado.
"""

import uuid
from typing import Dict

import pytest

from agentes.handler_registrar_licao import executar_registro


class BackendInMemory:
    """Backend B2 simulado usando dicionário em memória."""

    def __init__(self):
        self.store: Dict[str, str] = {}

    def b2_salvar(self, chave: str, valor: str) -> None:
        self.store[chave] = valor

    def b2_baixar(self, chave: str) -> str:
        # Levanta KeyError se a chave não existir, simulando falha de leitura.
        return self.store[chave]

    def b2_listar(self) -> list:
        return list(self.store.keys())


def montar_texto(problema, causa, solucao, regra):
    """Reproduz o formato que ``registrar_licao_real`` grava no backend.
    O código exato está encapsulado na implementação real; aqui usamos a
    mesma lógica mínima para gerar a chave esperada nos testes.
    """
    # A chave normalmente é um UUID gerado internamente; como não temos
    # acesso ao algoritmo interno, usamos um placeholder que será substituído
    # pelo valor retornado pela função real.
    return f"{problema}\n{causa}\n{solucao}\n{regra}"


def test_executar_registro_sucesso():
    backend = BackendInMemory()

    resultado = executar_registro(
        b2_baixar=backend.b2_baixar,
        b2_salvar=backend.b2_salvar,
        problema="Erro de conexão",
        causa_raiz="Timeout",
        solucao_aplicada="Aumentar timeout",
        regra_preventiva="Retry com backoff",
        b2_listar=backend.b2_listar,
    )

    assert resultado["ok"] is True
    assert isinstance(resultado["fonte"], str) and resultado["fonte"]
    assert isinstance(resultado["id"], str) and resultado["id"]

    # Verifica que o conteúdo gravado corresponde ao esperado.
    chave = resultado["id"]
    conteudo_gravado = backend.b2_baixar(chave)
    esperado = montar_texto(
        "Erro de conexão",
        "Timeout",
        "Aumentar timeout",
        "Retry com backoff",
    )
    assert conteudo_gravado == esperado


def test_executar_registro_falha_na_leitura(monkeypatch):
    backend = BackendInMemory()

    # Monkeypatch b2_baixar para devolver conteúdo corrompido.
    def b2_baixar_corrompido(chave: str) -> str:
        return "conteúdo corrompido"

    resultado = executar_registro(
        b2_baixar=b2_baixar_corrompido,
        b2_salvar=backend.b2_salvar,
        problema="Bug de UI",
        causa_raiz="Estado inconsistente",
        solucao_aplicada="Resetar estado",
        regra_preventiva="Validar antes de aplicar",
        b2_listar=backend.b2_listar,
    )

    # Quando a leitura não confere, a implementação real deve retornar ok=False.
    assert resultado["ok"] is False
    # Mesmo em falha, a função ainda devolve fonte e id (podem ser vazios).
    assert isinstance(resultado["fonte"], str)
    assert isinstance(resultado["id"], str)

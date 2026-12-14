# -*- coding: utf-8 -*-
"""
Handler para registrar lição de persistência usando a implementação real.

Este módulo expõe a função ``executar_registro`` que recebe os adaptadores
necessários e delega à função ``registrar_licao_real`` definida em
``agentes.zeus_adaptadores_licoes``.  O retorno é um dicionário contendo
``ok``, ``fonte`` e ``id`` conforme esperado pelos testes.
"""

from typing import Any, Callable, Dict

# Importa a implementação real que já existe no projeto.
from agentes.zeus_adaptadores_licoes import registrar_licao_real


def executar_registro(
    b2_baixar: Callable[[str], str],
    b2_salvar: Callable[[str, str], None],
    problema: str,
    causa_raiz: str,
    solucao_aplicada: str,
    regra_preventiva: str,
    b2_listar: Callable[[], list] | None = None,
    espelho: Any | None = None,
    getenv: Callable[[str], str] | None = None,
    origem: str = "",
    resultado: str = "aplicada",
) -> Dict[str, Any]:
    """Executa o registro da lição usando a lógica real.

    Parameters
    ----------
    b2_baixar, b2_salvar, ... : adaptadores fornecidos pelo bot.
    origem, resultado : metadados opcionais.

    Returns
    -------
    dict
        {'ok': bool, 'fonte': str, 'id': str}
    """
    # delega à implementação oficial
    return registrar_licao_real(
        b2_baixar=b2_baixar,
        b2_salvar=b2_salvar,
        problema=problema,
        causa_raiz=causa_raiz,
        solucao_aplicada=solucao_aplicada,
        regra_preventiva=regra_preventiva,
        b2_listar=b2_listar,
        espelho=espelho,
        getenv=getenv,
        origem=origem,
        resultado=resultado,
    )

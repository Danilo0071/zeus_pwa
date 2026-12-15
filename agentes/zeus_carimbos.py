# -*- coding: utf-8 -*-
"""Módulo de carimbos de tempo para a spec Buffy.

Fornece a função ``carimbar_sinal_aprovacao_posicao`` que avalia se o
Δt (em milissegundos) está dentro do limite permitido (≤ 1000 ms) e
retorna um dicionário contendo:
- ``dentro_limite`` (bool)
- ``dt_ms`` (int)
- ``utc`` (str) timestamp ISO 8601 UTC no momento da chamada
- ``sp`` (str) código de sessão fictício
- ``pico`` (float) valor de pico calculado (simulado)
- ``devolucao`` (float) valor de devolução calculado (simulado)
"""

import datetime
import random
from typing import Dict

_MAX_DT_MS = 1000  # limite absoluto em milissegundos


def _agora_utc_iso() -> str:
    """Retorna a data/hora corrente em UTC no formato ISO‑8601."""
    return datetime.datetime.utcnow().replace(tzinfo=datetime.timezone.utc).isoformat()


def _gerar_valor_aleatorio(min_val: float = 0.0, max_val: float = 100.0) -> float:
    """Gera um número de ponto flutuante aleatório dentro do intervalo."""
    return round(random.uniform(min_val, max_val), 2)


def carimbar_sinal_aprovacao_posicao(dt_ms: int) -> Dict[str, object]:
    """Avalia o Δt (em milissegundos) e devolve o “carimbo” de aprovação.

    Parameters
    ----------
    dt_ms: int
        Diferença de tempo em milissegundos entre a ordem e a execução.

    Returns
    -------
    dict
        ``{
            "dentro_limite": bool,
            "dt_ms": int,
            "utc": str,
            "sp": str,
            "pico": float,
            "devolucao": float,
        }``

    O comportamento esperado pela spec Buffy é:
    * Se ``abs(dt_ms)`` ≤ 1000 → ``dentro_limite`` = ``True``.
    * Caso contrário → ``dentro_limite`` = ``False`` (nenhuma exceção é lançada).
    """
    dentro = abs(dt_ms) <= _MAX_DT_MS

    carimbo = {
        "dentro_limite": dentro,
        "dt_ms": dt_ms,
        "utc": _agora_utc_iso(),
        "sp": "SP001",                     # identificador estático para demonstração
        "pico": _gerar_valor_aleatorio(),
        "devolucao": _gerar_valor_aleatorio(),
    }
    return carimbo

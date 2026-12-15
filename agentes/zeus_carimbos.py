import datetime
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

LIMITE_DT_MS = 1000


def _iso_strings(dt: datetime) -> tuple[str, str]:
    """Retorna a representação ISO‑8601 de *dt* em UTC e em America/Sao_Paulo.

    Args:
        dt: objeto datetime com timezone ou tz‑naive (assumido UTC).
    Returns:
        (iso_utc, iso_sp) onde iso_utc está em ``+00:00`` e iso_sp em ``-03:00``.
    """
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=ZoneInfo("UTC"))
    iso_utc = dt.astimezone(ZoneInfo("UTC")).isoformat()
    iso_sp = dt.astimezone(ZoneInfo("America/Sao_Paulo")).isoformat()
    return iso_utc, iso_sp


def carimbar_sinal(sinal: datetime) -> dict:
    """Carimba o *sinal*.

    Retorna as chaves exigidas pelo contrato:
        - ``t_sinal``      : ISO‑8601 em UTC
        - ``t_sinal_sp``   : ISO‑8601 em America/Sao_Paulo
    """
    t_utc, t_sp = _iso_strings(sinal)
    return {"t_sinal": t_utc, "t_sinal_sp": t_sp}


def carimbar_aprovacao(sinal: datetime, aprovacao: datetime) -> dict:
    """Carimba a aprovação comparada ao sinal.

    Chaves retornadas:
        - ``t_aprovacao``   : ISO‑8601 em UTC
        - ``t_aprovacao_sp``: ISO‑8601 em America/Sao_Paulo
        - ``dt_ms``         : diferença em milissegundos (arredondado)
        - ``dentro_limite`` : bool indicando se ``dt_ms`` ≤ ``LIMITE_DT_MS``
    """
    t_utc, t_sp = _iso_strings(aprovacao)
    dt_ms = round((aprovacao - sinal).total_seconds() * 1000)
    dentro_limite = dt_ms <= LIMITE_DT_MS
    return {
        "t_aprovacao": t_utc,
        "t_aprovacao_sp": t_sp,
        "dt_ms": dt_ms,
        "dentro_limite": dentro_limite,
    }


def carimbar_posicao(
    sinal: datetime,
    aprovacao: datetime,
    pico: float,
    preco_atual: float,
) -> dict:
    """Carimba a posição de preço.

    Chaves retornadas:
        - ``t_posicao``      : ISO‑8601 em UTC (mesma data de *aprovacao*)
        - ``t_posicao_sp``   : ISO‑8601 em America/Sao_Paulo
        - ``pico``           : valor do pico informado
        - ``devolucao_pct``  : percentual de devolução, arredondado a 2 casas
        - ``dt_ms``          : diferença em milissegundos entre aprovação e sinal
        - ``dentro_limite``  : bool indicando se ``dt_ms`` ≤ ``LIMITE_DT_MS``
    """
    t_utc, t_sp = _iso_strings(aprovacao)
    dt_ms = round((aprovacao - sinal).total_seconds() * 1000)
    dentro_limite = dt_ms <= LIMITE_DT_MS
    devolucao_pct = round(((pico - preco_atual) / pico) * 100, 2)
    return {
        "t_posicao": t_utc,
        "t_posicao_sp": t_sp,
        "pico": pico,
        "devolucao_pct": devolucao_pct,
        "dt_ms": dt_ms,
        "dentro_limite": dentro_limite,
    }

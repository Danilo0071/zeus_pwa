import datetime
from datetime import timezone, timedelta
from zoneinfo import ZoneInfo

LIMITE_DT_MS = 1000


def _now_utc():
    """Retorna o instante atual em UTC."""
    return datetime.datetime.now(timezone.utc)


def carimbar_sinal(agora: datetime.datetime | None = None):
    """Retorna os carimbos de tempo do sinal.

    Args:
        agora: instante opcional (UTC). Se ``None`` usa o instante atual.

    Returns:
        dict com as chaves ``t_sinal`` (ISO UTC) e ``t_sinal_sp`` (ISO America/Sao_Paulo).
    """
    agora = agora or _now_utc()
    return {
        "t_sinal": agora.isoformat(),
        "t_sinal_sp": agora.astimezone(ZoneInfo("America/Sao_Paulo")).isoformat(),
    }


def carimbar_aprovacao(t_sinal_iso: str, agora: datetime.datetime | None = None):
    """Carimba a aprovação a partir do sinal.

    Args:
        t_sinal_iso: string ISO do sinal (UTC).
        agora: instante da aprovação (UTC). Se ``None`` usa o instante atual.

    Returns:
        dict com as chaves ``t_aprovacao``, ``t_aprovacao_sp``, ``dt_ms`` e ``dentro_limite``.
    """
    t_sinal = datetime.datetime.fromisoformat(t_sinal_iso)
    agora = agora or _now_utc()
    dt = agora - t_sinal
    dt_ms = round(dt.total_seconds() * 1000)
    dentro_limite = dt_ms <= LIMITE_DT_MS
    return {
        "t_aprovacao": agora.isoformat(),
        "t_aprovacao_sp": agora.astimezone(ZoneInfo("America/Sao_Paulo")).isoformat(),
        "dt_ms": dt_ms,
        "dentro_limite": dentro_limite,
    }


def carimbar_posicao(
    t_sinal_iso: str,
    t_aprovacao_iso: str,
    preco_entrada: float,
    pico: float,
    preco_atual: float,
    agora: datetime.datetime | None = None,
):
    """Carimba a posição a partir do sinal e da aprovação.

    Args:
        t_sinal_iso: ISO do sinal (UTC).
        t_aprovacao_iso: ISO da aprovação (UTC).
        preco_entrada: preço de entrada (não usado no cálculo, mantido por contrato).
        pico: preço máximo atingido.
        preco_atual: preço corrente.
        agora: instante da posição (UTC). Se ``None`` usa o instante atual.

    Returns:
        dict com as chaves ``t_posicao``, ``t_posicao_sp``, ``pico``, ``devolucao_pct`` e ``dt_ms``.
    """
    t_sinal = datetime.datetime.fromisoformat(t_sinal_iso)
    t_aprov = datetime.datetime.fromisoformat(t_aprovacao_iso)
    agora = agora or _now_utc()
    dt_ms = round((t_aprov - t_sinal).total_seconds() * 1000)
    devolucao_pct = round((pico - preco_atual) / pico * 100, 2)
    return {
        "t_posicao": agora.isoformat(),
        "t_posicao_sp": agora.astimezone(ZoneInfo("America/Sao_Paulo")).isoformat(),
        "pico": pico,
        "devolucao_pct": devolucao_pct,
        "dt_ms": dt_ms,
    }

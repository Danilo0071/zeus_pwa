import datetime
from datetime import timezone, datetime, timedelta
from zoneinfo import ZoneInfo

# Constante de limite em milissegundos
LIMITE_DT_MS = 1000


def _now_utc() -> datetime:
    """Retorna o instante atual em UTC com tzinfo."""
    return datetime.now(timezone.utc)


def _to_iso(dt: datetime, tz: timezone | ZoneInfo) -> str:
    """Converte datetime para string ISO 8601 no fuso informado."""
    return dt.astimezone(tz).isoformat()


def carimbar_sinal(agora: datetime | None = None) -> dict:
    """Gera o carimbo de sinal.

    Args:
        agora: datetime opcional (deve estar em UTC). Se ``None`` usa o instante atual.

    Returns:
        dict com ``t_sinal`` (ISO UTC) e ``t_sinal_sp`` (ISO America/Sao_Paulo).
    """
    t = agora if agora is not None else _now_utc()
    if t.tzinfo is None:
        t = t.replace(tzinfo=timezone.utc)
    return {
        "t_sinal": _to_iso(t, timezone.utc),
        "t_sinal_sp": _to_iso(t, ZoneInfo("America/Sao_Paulo")),
    }


def carimbar_aprovacao(t_sinal_iso: str, agora: datetime | None = None) -> dict:
    """Gera o carimbo de aprovação a partir do carimbo de sinal.

    Args:
        t_sinal_iso: string ISO do carimbo de sinal (UTC).
        agora: datetime opcional para o momento da aprovação.

    Returns:
        dict com ``t_aprovacao``, ``t_aprovacao_sp``, ``dt_ms`` e ``dentro_limite``.
    """
    t_sinal = datetime.fromisoformat(t_sinal_iso)
    if t_sinal.tzinfo is None:
        t_sinal = t_sinal.replace(tzinfo=timezone.utc)
    t_aprov = agora if agora is not None else _now_utc()
    if t_aprov.tzinfo is None:
        t_aprov = t_aprov.replace(tzinfo=timezone.utc)
    dt_ms = int((t_aprov - t_sinal).total_seconds() * 1000)
    return {
        "t_aprovacao": _to_iso(t_aprov, timezone.utc),
        "t_aprovacao_sp": _to_iso(t_aprov, ZoneInfo("America/Sao_Paulo")),
        "dt_ms": dt_ms,
        "dentro_limite": dt_ms <= LIMITE_DT_MS,
    }


def carimbar_posicao(
    t_sinal_iso: str,
    t_aprovacao_iso: str,
    preco_entrada: float,
    pico: float,
    preco_atual: float,
    agora: datetime | None = None,
) -> dict:
    """Gera o carimbo de posição a partir dos carimbos de sinal e aprovação.

    Args:
        t_sinal_iso: ISO UTC do carimbo de sinal.
        t_aprovacao_iso: ISO UTC do carimbo de aprovação.
        preco_entrada: preço de entrada da operação.
        pico: preço máximo atingido.
        preco_atual: preço corrente.
        agora: datetime opcional para o instante da posição.

    Returns:
        dict com ``t_posicao``, ``t_posicao_sp``, ``pico``, ``devolucao_pct`` e ``dt_ms``.
    """
    t_sinal = datetime.fromisoformat(t_sinal_iso)
    t_aprov = datetime.fromisoformat(t_aprovacao_iso)
    if t_sinal.tzinfo is None:
        t_sinal = t_sinal.replace(tzinfo=timezone.utc)
    if t_aprov.tzinfo is None:
        t_aprov = t_aprov.replace(tzinfo=timezone.utc)
    dt_ms = int((t_aprov - t_sinal).total_seconds() * 1000)
    t_pos = agora if agora is not None else _now_utc()
    if t_pos.tzinfo is None:
        t_pos = t_pos.replace(tzinfo=timezone.utc)
    devolucao_pct = round(((pico - preco_atual) / pico) * 100, 2) if pico != 0 else 0.0
    return {
        "t_posicao": _to_iso(t_pos, timezone.utc),
        "t_posicao_sp": _to_iso(t_pos, ZoneInfo("America/Sao_Paulo")),
        "pico": pico,
        "devolucao_pct": devolucao_pct,
        "dt_ms": dt_ms,
    }

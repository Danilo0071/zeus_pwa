'''Módulo para carimbar sinais de aprovação de posição conforme spec Buffy.

Função principal:
    carimbar_sinal_aprovacao_posicao(timestamp_iso: str) -> int
Retorna o delta em milissegundos entre o timestamp fornecido (ISO 8601, TZ
implícita ou 'Z') e o momento atual no fuso horário de São Paulo.
Levanta ValueError se o delta for maior que 1000 ms.
'''

from datetime import datetime, timezone, timedelta
from zoneinfo import ZoneInfo


def _parse_iso(ts: str) -> datetime:
    """Converte string ISO‑8601 em objeto datetime com tzinfo.

    Aceita formatos com ou sem offset; assume UTC quando o offset não está
    presente.
    """
    try:
        dt = datetime.fromisoformat(ts)
    except ValueError as exc:
        raise ValueError(f"Timestamp inválido: {ts}") from exc
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def carimbar_sinal_aprovacao_posicao(timestamp_iso: str) -> int:
    """Calcula Δt em milissegundos entre *timestamp_iso* e agora (São Paulo).

    Args:
        timestamp_iso: string ISO 8601.

    Returns:
        Delta em milissegundos (int, pode ser positivo ou negativo).

    Raises:
        ValueError: se |Δt| > 1000 ms.
    """
    ts = _parse_iso(timestamp_iso).astimezone(ZoneInfo("America/Sao_Paulo"))
    now = datetime.now(ZoneInfo("America/Sao_Paulo"))
    delta = now - ts
    delta_ms = int(delta.total_seconds() * 1000)
    if abs(delta_ms) > 1000:
        raise ValueError(f"Δt fora do limite: {delta_ms} ms")
    return delta_ms

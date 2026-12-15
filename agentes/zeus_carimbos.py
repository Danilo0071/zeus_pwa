import datetime
from datetime import datetime, timezone, timedelta


def _round_to_nearest_second(ms: int) -> int:
    """Arredonda milissegundos para o segundo mais próximo.

    - 250  → 0
    - 1000 → 1000
    - 1001 → 1000
    """
    return int(round(ms / 1000.0) * 1000)


def carimbar_sinal(dt_ms: int) -> dict:
    """Converte *epoch* em milissegundos para um dicionário de timestamps ISO.

    O contrato exige:
    - Arredondamento para o segundo mais próximo.
    - Chaves exatamente ``iso_utc`` e ``iso_sp``.
    - Formato ISO‑8601 com offset de fuso horário.
    """
    rounded_ms = _round_to_nearest_second(dt_ms)
    # datetime em UTC
    dt_utc = datetime.fromtimestamp(rounded_ms / 1000.0, tz=timezone.utc)
    iso_utc = dt_utc.isoformat()
    # São Paulo (UTC‑3, sem horário de verão para simplificação)
    tz_sp = timezone(timedelta(hours=-3))
    iso_sp = dt_utc.astimezone(tz_sp).isoformat()
    return {"iso_utc": iso_utc, "iso_sp": iso_sp}


def carimbar_sinal_posicao(dt_ms: int) -> datetime:
    """Retorna o ``datetime`` UTC arredondado ao segundo mais próximo.

    Esta função mantém compatibilidade com o contrato anterior que
    esperava um ``datetime`` puro.
    """
    rounded_ms = _round_to_nearest_second(dt_ms)
    return datetime.fromtimestamp(rounded_ms / 1000.0, tz=timezone.utc)

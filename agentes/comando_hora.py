from datetime import datetime, timezone

try:
    # Python 3.9+
    from zoneinfo import ZoneInfo
except ImportError:  # pragma: no cover
    # Fallback apenas para ambientes que ainda não tenham zoneinfo nativo.
    from backports.zoneinfo import ZoneInfo

# Fuso horário oficial de São Paulo (Brasil)
SAO_PAULO_TZ = ZoneInfo("America/Sao_Paulo")


def get_time_in_sao_paulo(now: datetime | None = None) -> datetime:
    """Retorna a hora atual (ou a fornecida) convertida para o fuso horário de São Paulo.

    - Se ``now`` for ``None`` usa ``datetime.now(timezone.utc)`` como referência.
    - Caso ``now`` não possua informação de fuso, assume UTC.
    - O resultado tem tzinfo ``America/Sao_Paulo``.
    """
    if now is None:
        now = datetime.now(timezone.utc)
    # Garante que o datetime esteja em UTC antes da conversão.
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    return now.astimezone(SAO_PAULO_TZ)


if __name__ == "__main__":
    # Execução rápida para demonstração.
    print("Hora em São Paulo:", get_time_in_sao_paulo())

'''Módulo de carimbos de tempo para sinal, aprovação e posição.

Este módulo contém as funções exigidas pela especificação do PR #277.
Todas as conversões são feitas em UTC e a diferença de tempo entre
sinal e aprovação é arredondada usando `round`, conforme solicitado.
''' 

from datetime import datetime, timezone, timedelta
from zoneinfo import ZoneInfo


def carimbar_sinal(dt_ms: int) -> datetime:
    """Converte milissegundos desde epoch para um ``datetime`` UTC.

    Args:
        dt_ms: Timestamp em milissegundos.
    Returns:
        ``datetime`` em UTC correspondente ao timestamp.
    """
    return datetime.fromtimestamp(dt_ms / 1000, tz=timezone.utc)


def carimbar_aprovacao(dt_ms: int) -> datetime:
    """Converte milissegundos desde epoch para um ``datetime`` UTC.

    Idêntica a :func:`carimbar_sinal`, mantida separadamente para atender
    à assinatura exigida pela especificação.
    """
    return datetime.fromtimestamp(dt_ms / 1000, tz=timezone.utc)


def carimbar_posicao(dt_ms: int) -> datetime:
    """Converte milissegundos desde epoch para um ``datetime`` UTC.

    Idêntica a :func:`carimbar_sinal`, mantida separadamente para atender
    à assinatura exigida pela especificação.
    """
    return datetime.fromtimestamp(dt_ms / 1000, tz=timezone.utc)


def delta_t(sinal: datetime, aprov: datetime) -> int:
    """Calcula a diferença em milissegundos entre aprovação e sinal.

    A diferença é arredondada usando ``round`` para evitar o erro de
    truncamento que ocorria com ``int``.
    """
    return round((aprov - sinal).total_seconds() * 1000)


def limite_t(sinal: datetime, limite_ms: int) -> datetime:
    """Retorna o ``datetime`` que representa o limite a partir do sinal.
    """
    return sinal + timedelta(milliseconds=limite_ms)


def horario_brasilia(dt: datetime) -> datetime:
    """Converte um ``datetime`` UTC para o fuso horário de Brasília.
    """
    return dt.astimezone(ZoneInfo('America/Sao_Paulo'))

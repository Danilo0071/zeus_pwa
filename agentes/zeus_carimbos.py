import datetime
import typing

def gerar_carimbo(delta_segundos: float = 0) -> str:
    """Retorna um carimbo de tempo (timestamp) em ISO‑8601.

    Args:
        delta_segundos: Quantidade de segundos a ser adicionada ao instante
            atual. Útil para gerar carimbos futuros de acordo com a spec
            "Buffy".

    Returns:
        String formatada no padrão ISO‑8601 com precisão de microssegundos.
    """
    agora = datetime.datetime.utcnow()
    if delta_segundos:
        agora += datetime.timedelta(seconds=delta_segundos)
    return agora.isoformat(timespec='microseconds') + 'Z'

def delta_entre(carimbo_inicio: str, carimbo_fim: str) -> float:
    """Calcula a diferença em segundos entre dois carimbos ISO‑8601.

    Args:
        carimbo_inicio: Timestamp de início.
        carimbo_fim: Timestamp de fim.

    Returns:
        Diferença em segundos (float, pode ser negativo).
    """
    fmt = "%Y-%m-%dT%H:%M:%S.%fZ"
    inicio = datetime.datetime.strptime(carimbo_inicio, fmt)
    fim = datetime.datetime.strptime(carimbo_fim, fmt)
    return (fim - inicio).total_seconds()

# Handler real usado pelo sistema de trade
def handler_carimbos(delta: float = 0) -> typing.Dict[str, str]:
    """Interface esperada pelo pipeline de trade.

    Gera um carimbo atual (ou futuro) e devolve um dicionário simples que
    pode ser serializado em JSON.
    """
    carimbo = gerar_carimbo(delta)
    return {"carimbo": carimbo}

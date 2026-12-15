import datetime
from datetime import timezone

def _round_to_nearest_second(dt_ms: int) -> int:
    """Arredonda o timestamp em milissegundos para o segundo mais próximo.

    O algoritmo converte o valor para segundos, aplica ``round`` e volta para
    milissegundos.
    """
    # Converte para segundos (float), arredonda e volta para milissegundos
    return int(round(dt_ms / 1000.0)) * 1000

def carimbar_sinal(dt_ms: int) -> datetime.datetime:
    """Retorna ``datetime`` UTC do *sinal* a partir de ``dt_ms``.

    O timestamp é arredondado para o segundo mais próximo antes da conversão.
    """
    rounded_ms = _round_to_nearest_second(dt_ms)
    return datetime.datetime.fromtimestamp(rounded_ms / 1000.0, tz=timezone.utc)

def carimbar_aprovacao(dt_ms: int) -> datetime.datetime:
    """Retorna ``datetime`` UTC da *aprovação* a partir de ``dt_ms``.

    O comportamento é idêntico a :func:`carimbar_sinal`, mantendo a mesma
    assinatura para compatibilidade com o contrato original da PR #277.
    """
    rounded_ms = _round_to_nearest_second(dt_ms)
    return datetime.datetime.fromtimestamp(rounded_ms / 1000.0, tz=timezone.utc)

def carimbar_posicao(dt_ms: int) -> datetime.datetime:
    """Retorna ``datetime`` UTC da *posição* a partir de ``dt_ms``.

    Também utiliza o arredondamento para o segundo mais próximo.
    """
    rounded_ms = _round_to_nearest_second(dt_ms)
    return datetime.datetime.fromtimestamp(rounded_ms / 1000.0, tz=timezone.utc)

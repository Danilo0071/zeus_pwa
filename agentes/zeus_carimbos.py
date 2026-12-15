import datetime
from datetime import datetime, timezone, timedelta
from zoneinfo import ZoneInfo

LIMITE_DT_MS = 1000


def _now_utc(agora: datetime | None) -> datetime:
    """Retorna o instante atual em UTC.
    Se ``agora`` for informado, ele já deve estar em UTC e será usado.
    """
    return agora if agora is not None else datetime.now(timezone.utc)


def carimbar_sinal(agora: datetime | None = None) -> dict:
    """Marca o instante do sinal.

    Retorna um dicionário com o timestamp em UTC (campo ``t_sinal``) e
    o mesmo instante convertido para o fuso de São Paulo (campo ``t_sinal_sp``).
    """
    agora_utc = _now_utc(agora)
    t_sinal = agora_utc.isoformat()
    t_sinal_sp = agora_utc.astimezone(ZoneInfo("America/Sao_Paulo")).isoformat()
    return {"t_sinal": t_sinal, "t_sinal_sp": t_sinal_sp}


def carimbar_aprovacao(t_sinal: str, agora: datetime | None = None) -> dict:
    """Marca o instante de aprovação a partir de um sinal já registrado.

    ``t_sinal`` deve ser a string ISO retornada por :func:`carimbar_sinal`.
    O dicionário retornado contém os timestamps em UTC e no fuso de São Paulo,
    o delta em milissegundos (``dt_ms``) e o flag ``dentro_limite`` que indica
    se ``dt_ms`` está dentro do limite de ``LIMITE_DT_MS``.
    """
    sinal_dt = datetime.fromisoformat(t_sinal)
    agora_utc = _now_utc(agora)
    dt_ms = round((agora_utc - sinal_dt).total_seconds() * 1000)
    dentro_limite = dt_ms <= LIMITE_DT_MS
    t_aprovacao = agora_utc.isoformat()
    t_aprovacao_sp = agora_utc.astimezone(ZoneInfo("America/Sao_Paulo")).isoformat()
    return {
        "t_aprovacao": t_aprovacao,
        "t_aprovacao_sp": t_aprovacao_sp,
        "dt_ms": dt_ms,
        "dentro_limite": dentro_limite,
    }


def carimbar_posicao(
    t_sinal: str,
    t_aprovacao: str,
    preco_entrada: float,
    pico: float,
    preco_atual: float,
    agora: datetime | None = None,
) -> dict:
    """Marca o instante de posição a partir de sinal e aprovação.

    Calcula a devolução percentual a partir do ``pico`` e do ``preco_atual``
    e o delta em milissegundos entre o instante da chamada (ou ``agora``) e
    o timestamp de aprovação.
    """
    aprov_dt = datetime.fromisoformat(t_aprovacao)
    agora_utc = _now_utc(agora)
    dt_ms = round((agora_utc - aprov_dt).total_seconds() * 1000)
    devolucao_pct = round((pico - preco_atual) / pico * 100, 2)
    t_posicao = agora_utc.isoformat()
    t_posicao_sp = agora_utc.astimezone(ZoneInfo("America/Sao_Paulo")).isoformat()
    return {
        "t_posicao": t_posicao,
        "t_posicao_sp": t_posicao_sp,
        "pico": pico,
        "devolucao_pct": devolucao_pct,
        "dt_ms": dt_ms,
    }

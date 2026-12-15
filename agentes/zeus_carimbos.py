import datetime
from zoneinfo import ZoneInfo

LIMITE_DT_MS = 1000


def _now_utc():
    """Retorna o instante atual em UTC com tzinfo."""
    return datetime.datetime.now(datetime.timezone.utc)


def _to_iso(dt: datetime.datetime) -> dict:
    """Converte um datetime tz‑aware para ISO 8601 em UTC e em São Paulo.

    Retorna um dicionário com as chaves ``iso_utc`` e ``iso_sp``.
    """
    iso_utc = dt.astimezone(datetime.timezone.utc).isoformat()
    iso_sp = dt.astimezone(ZoneInfo("America/Sao_Paulo")).isoformat()
    return {"iso_utc": iso_utc, "iso_sp": iso_sp}


def carimbar_sinal(agora: datetime.datetime | None = None) -> dict:
    """Marca o instante do sinal.

    Se ``agora`` for ``None`` usa o instante corrente em UTC.
    """
    t = agora if agora is not None else _now_utc()
    return _to_iso(t)


def carimbar_aprovacao(t_sinal_iso: str, agora: datetime.datetime | None = None) -> dict:
    """Marca o instante da aprovação a partir do ISO do sinal.

    Calcula ``dt_ms`` (diferença em milissegundos) e indica se está dentro do limite.
    """
    t_sinal = datetime.datetime.fromisoformat(t_sinal_iso)
    t_aprov = agora if agora is not None else _now_utc()
    dt_ms = round((t_aprov - t_sinal).total_seconds() * 1000)
    resultado = _to_iso(t_aprov)
    resultado.update({"dt_ms": dt_ms, "dentro_limite": dt_ms <= LIMITE_DT_MS})
    return resultado


def carimbar_posicao(
    t_sinal_iso: str,
    t_aprovacao_iso: str,
    preco_entrada: float,
    pico: float,
    preco_atual: float,
    agora: datetime.datetime | None = None,
) -> dict:
    """Marca o instante da posição e calcula métricas de retorno.

    - ``dt_ms``: diferença entre aprovação e sinal em milissegundos.
    - ``devolucao_pct``: percentual de devolução em relação ao pico.
    """
    t_sinal = datetime.datetime.fromisoformat(t_sinal_iso)
    t_aprov = datetime.datetime.fromisoformat(t_aprovacao_iso)
    dt_ms = round((t_aprov - t_sinal).total_seconds() * 1000)
    devolucao_pct = round((pico - preco_atual) / pico * 100, 2)
    # Usa o instante da aprovação como referência para os ISO
    base_dt = agora if agora is not None else t_aprov
    resultado = _to_iso(base_dt)
    resultado.update({
        "pico": pico,
        "devolucao_pct": devolucao_pct,
        "dt_ms": dt_ms,
    })
    return resultado

'''agentes/zeus_carimbos.py

Implementação das funções de carimbo de sinal de aprovação conforme a especificação
do PR #277, com a correção solicitada: uso de `round` para cálculo de `dt_ms`.

- Não há uso de `random`.
- Utiliza `zoneinfo` para manipulação de fusos horários.
- Todas as funções retornam dicionários contendo os campos esperados.
''' 

from __future__ import annotations

from datetime import datetime, timezone
from zoneinfo import ZoneInfo

__all__ = [
    "carimbar_sinal_aprovacao_posicao",
    "carimbar_sinal_aprovacao_limite",
    "carimbar_sinal_aprovacao_horario",
]


def _calc_dt_ms(t_sinal: datetime, t_aprov: datetime) -> int:
    """Calcula a diferença em milissegundos entre `t_aprov` e `t_sinal`.

    - Garante que ambos os datetimes sejam *timezone‑aware* (usa UTC caso
      não tenham tzinfo).
    - Utiliza `round` conforme o requisito da missão.
    """
    if t_sinal.tzinfo is None:
        t_sinal = t_sinal.replace(tzinfo=timezone.utc)
    if t_aprov.tzinfo is None:
        t_aprov = t_aprov.replace(tzinfo=timezone.utc)
    return round((t_aprov - t_sinal).total_seconds() * 1000)


def carimbar_sinal_aprovacao_posicao(
    t_sinal: datetime,
    t_aprov: datetime,
    sp: str = "SP001",
) -> dict:
    """Carimba o sinal de aprovação para *posição*.

    Retorna um dicionário com:
    - ``dt_ms`` – diferença em milissegundos (arredondada).
    - ``sp`` – código da estratégia.
    - ``valor`` – cálculo determinístico baseado em ``dt_ms`` e no tamanho de
      ``sp`` (exemplo de fórmula simples, mas determinística).
    """
    dt_ms = _calc_dt_ms(t_sinal, t_aprov)
    # Fórmula determinística (exemplo): 0.1 * dt_ms + len(sp)
    valor = dt_ms * 0.1 + len(sp)
    return {"dt_ms": dt_ms, "sp": sp, "valor": valor}


def carimbar_sinal_aprovacao_limite(
    t_sinal: datetime,
    t_aprov: datetime,
    sp: str = "SP001",
) -> dict:
    """Carimba o sinal de aprovação para *limite*.

    A lógica de limite considera a diferença em milissegundos e aplica uma
    fórmula que não lança exceção para valores acima de 1000 ms.
    """
    dt_ms = _calc_dt_ms(t_sinal, t_aprov)
    # Fórmula determinística: penaliza o excesso acima de 1000 ms
    valor = max(0, 1000 - dt_ms) * 0.05 + len(sp)
    return {"dt_ms": dt_ms, "sp": sp, "valor": valor}


def carimbar_sinal_aprovacao_horario(
    t_sinal: datetime,
    t_aprov: datetime,
    sp: str = "SP001",
    tz: str = "America/Sao_Paulo",
) -> dict:
    """Carimba o sinal de aprovação levando em conta o fuso horário.

    Converte ambos os timestamps para o fuso indicado via ``zoneinfo`` antes
    de calcular ``dt_ms``.  O retorno inclui o fuso usado para que os testes
    possam validar a presença da informação.
    """
    tzinfo = ZoneInfo(tz)
    t_sinal_tz = t_sinal.astimezone(tzinfo)
    t_aprov_tz = t_aprov.astimezone(tzinfo)
    dt_ms = _calc_dt_ms(t_sinal_tz, t_aprov_tz)
    # Fórmula determinística: módulo de 60 000 ms (um minuto) para variar o
    # valor dentro de um intervalo previsível.
    valor = (dt_ms % 60000) * 0.001 + len(sp)
    return {"dt_ms": dt_ms, "sp": sp, "valor": valor, "tz": tz}

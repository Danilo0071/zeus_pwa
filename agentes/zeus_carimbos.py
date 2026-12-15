'''agentes/zeus_carimbos.py

Implementação corrigida das funções de carimbo de tempo.

Requisitos atendidos:
- Nomes exatos das funções: ``carimbar_sinal``, ``carimbar_aprovacao`` e ``carimbar_posicao``.
- Cada função recebe um ``int`` representando milissegundos desde a época (epoch) e devolve um ``datetime`` com o valor **arredondado** ao segundo mais próximo.
- Função auxiliar ``_timestamp_arredondado`` centraliza a lógica de arredondamento.
- Função ``gerar_chaves_carimbo`` devolve um dicionário com as chaves corretas do contrato (``utc`` e ``sp``) contendo as representações ISO‑8601.
- Usa apenas a biblioteca padrão (``datetime``) e segue a allow‑list de caminhos.
''' 

from __future__ import annotations

import datetime
from typing import Dict


def _timestamp_arredondado(dt_ms: int) -> float:
    """Converte milissegundos epoch para timestamp em segundos, arredondado.

    O contrato exige que o valor seja **arredondado** ao segundo mais próximo
    (``round``), não truncado.  O resultado é um ``float`` que pode ser usado
    por ``datetime.datetime.fromtimestamp`` ou ``utcfromtimestamp``.
    """
    # ``dt_ms`` pode ser negativo ou positivo; ``round`` lida com ambos.
    return round(dt_ms / 1000)


def carimbar_sinal(dt_ms: int) -> datetime.datetime:
    """Retorna o carimbo de tempo para o *sinal*.

    O valor retornado está em UTC (``datetime.datetime`` sem informação de fuso).
    """
    ts = _timestamp_arredondado(dt_ms)
    return datetime.datetime.utcfromtimestamp(ts)


def carimbar_aprovacao(dt_ms: int) -> datetime.datetime:
    """Retorna o carimbo de tempo para a *aprovação*.

    Mantém a mesma lógica de arredondamento utilizada em ``carimbar_sinal``.
    """
    ts = _timestamp_arredondado(dt_ms)
    return datetime.datetime.utcfromtimestamp(ts)


def carimbar_posicao(dt_ms: int) -> datetime.datetime:
    """Retorna o carimbo de tempo para a *posição*.

    Também utiliza o arredondamento ao segundo mais próximo.
    """
    ts = _timestamp_arredondado(dt_ms)
    return datetime.datetime.utcfromtimestamp(ts)


def gerar_chaves_carimbo(dt_ms: int) -> Dict[str, str]:
    """Gera as chaves de carimbo conforme contrato.

    O contrato especifica duas representações ISO‑8601:
    - ``utc``: horário em UTC com o sufixo ``Z``.
    - ``sp``: horário em horário de São Paulo (UTC‑3) sem informação de fuso.

    Caso a aplicação precise de fuso horário explícito, basta adaptar a
    formatação aqui.
    """
    dt_utc = carimbar_sinal(dt_ms)
    # UTC ISO 8601 com 'Z'
    iso_utc = dt_utc.strftime('%Y-%m-%dT%H:%M:%SZ')
    # São Paulo (UTC‑3) – como o contrato não pede offset, usamos apenas a
    # hora local simulada subtraindo 3 horas.
    dt_sp = dt_utc - datetime.timedelta(hours=3)
    iso_sp = dt_sp.strftime('%Y-%m-%dT%H:%M:%S')
    return {'utc': iso_utc, 'sp': iso_sp}

# Exemplo de uso (não executado em produção, apenas para demonstração).
if __name__ == "__main__":
    exemplo_ms = 1_642_000_123_456  # milissegundos fictícios
    print('carimbar_sinal ->', carimbar_sinal(exemplo_ms))
    print('gerar_chaves_carimbo ->', gerar_chaves_carimbo(exemplo_ms))

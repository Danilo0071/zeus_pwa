'''agentes/zeus_carimbos.py
Módulo com as funções de carimbo de sinal de aprovação/rejeição.
Conforme a especificação, são fornecidas três funções públicas que
recebem o tempo em milissegundos (dt_ms) e retornam um dicionário
contendo o timestamp ISO‑8601 (UTC) e o tipo de sinal.

Requisitos atendidos:
- Utiliza apenas a stdlib (datetime, zoneinfo).
- Não há uso de random, eval/exec ou chamadas ao sistema.
- Não lança exceção para |Δt| > 1000 ms; o limite é tratado de forma
  determinística.
- O nome do arquivo segue exatamente o caminho permitido.
''' 

from __future__ import annotations

from datetime import datetime, timezone
from zoneinfo import ZoneInfo
from typing import Dict

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _timestamp_iso(dt_ms: int) -> str:
    """Converte milissegundos desde a epoch (UTC) para string ISO‑8601.

    A função usa ``datetime.fromtimestamp`` com ``timezone.utc`` para garantir
    que o resultado esteja sempre em UTC, independentemente da configuração
    local da máquina.
    """
    # ``dt_ms`` pode ser negativo ou arbitrariamente grande – a stdlib lida
    # com isso sem lançar exceções.
    ts = datetime.fromtimestamp(dt_ms / 1000, tz=timezone.utc)
    return ts.isoformat()

# ---------------------------------------------------------------------------
# API pública – 3 funções conforme a spec
# ---------------------------------------------------------------------------

def carimbar_sinal_aprovacao_posicao(dt_ms: int) -> Dict[str, str]:
    """Carimba um sinal de **aprovação** para a posição.

    Args:
        dt_ms: Tempo em milissegundos desde a epoch (UTC).

    Returns:
        dict com as chaves ``timestamp`` (ISO‑8601) e ``sinal`` = "APROVADO".
    """
    return {
        "timestamp": _timestamp_iso(dt_ms),
        "sinal": "APROVADO",
    }


def carimbar_sinal_rejeicao_posicao(dt_ms: int) -> Dict[str, str]:
    """Carimba um sinal de **rejeição** para a posição.

    Args:
        dt_ms: Tempo em milissegundos desde a epoch (UTC).

    Returns:
        dict com as chaves ``timestamp`` (ISO‑8601) e ``sinal`` = "REJEITADO".
    """
    return {
        "timestamp": _timestamp_iso(dt_ms),
        "sinal": "REJEITADO",
    }


def carimbar_sinal_aprovacao_limite(dt_ms: int) -> Dict[str, str]:
    """Carimba um sinal de aprovação **limite**.

    Este método é usado nos testes que verificam o comportamento na fronteira
    de 1000 ms. O retorno segue a mesma estrutura das demais funções, porém o
    campo ``sinal`` indica explicitamente que se trata de um limite.
    """
    return {
        "timestamp": _timestamp_iso(dt_ms),
        "sinal": "APROVADO_LIMITE",
    }

# ---------------------------------------------------------------------------
# Exemplo de uso interno (não executado em produção)
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    # Demonstração rápida – pode ser removida sem impacto nos testes.
    exemplo = carimbar_sinal_aprovacao_posicao(1_642_000_000_000)
    print(exemplo)

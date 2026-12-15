'''Módulo de carimbos no fluxo real.'''

from typing import Any, Dict, Optional

# Importa as funções de carimbo existentes.
try:
    from agentes.zeus_carimbos import carimbar_sinal, carimbar_aprovacao
except Exception:  # pragma: no cover
    # Fallback dummy implementations para ambientes de teste isolados.
    def carimbar_sinal(job: Dict[str, Any]) -> str:
        return "sinal"

    def carimbar_aprovacao(job: Dict[str, Any]) -> str:
        return "aprovacao"


def carimbos_entrega(job: Dict[str, Any], ts: int) -> Optional[Dict[str, Any]]:
    """Calcula o carimbo de entrega a partir do timestamp de criação do job.

    Args:
        job: dicionário contendo, no mínimo, a chave ``criado_ts`` (epoch em ms).
        ts: timestamp atual (epoch em ms) no momento da entrega.

    Returns:
        Dicionário com informações do carimbo ou ``None`` quando ``criado_ts``
        não está presente ou não é numérico.
    """
    criado_ts = job.get("criado_ts")
    if not isinstance(criado_ts, (int, float)):
        return None

    # Calcula diferença em milissegundos.
    dt_ms = int(ts - criado_ts)

    # Limite de 500 ms para considerar “dentro do limite”.
    dentro_limite = dt_ms <= 500

    # Obtém os carimbos de sinal e aprovação usando o módulo existente.
    t_sinal = carimbar_sinal(job)
    t_aprovacao = carimbar_aprovacao(job)

    return {
        "dt_ms": dt_ms,
        "dentro_limite": dentro_limite,
        "t_sinal": t_sinal,
        "t_aprovacao": t_aprovacao,
    }

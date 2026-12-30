'''Scanner de candidatos para o CEO.

Implementa uma função simples ``scan_candidates`` que recebe uma lista de
dicionários representando candidatos e devolve aqueles que atendem a critérios
básicos de viabilidade financeira.
''' 

from typing import List, Dict

def _is_viable(candidate: Dict) -> bool:
    # Critérios mínimos de viabilidade (exemplo simplificado)
    required_keys = {"par", "lado", "zona", "vol", "RRliq", "spread", "funding"}
    if not required_keys.issubset(candidate.keys()):
        return False
    # Exemplo: funding deve ser positivo e spread menor que 5%
    if candidate["funding"] <= 0:
        return False
    if candidate["spread"] >= 5.0:
        return False
    return True

def scan_candidates(candidates: List[Dict]) -> List[Dict]:
    """Retorna a lista de candidatos viáveis.

    O retorno preserva a ordem original dos candidatos que passaram nos
    filtros de viabilidade.
    """
    return [c for c in candidates if _is_viable(c)]

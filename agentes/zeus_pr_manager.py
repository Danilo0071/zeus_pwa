import json
import os
from typing import List

# Assume these helpers exist in agentes/zeus_licoes.py
from agentes.zeus_licoes import registrar_licao, consultar_licoes

# Simulated PR storage (in memory for this example)
_APPROVED_PRS = {"#222": {"status": "approved", "merged": False}}

def is_approved_pr_pending(pr_numbers: List[str]) -> str:
    """Return the first PR number that is approved but not merged."""
    for pr in pr_numbers:
        info = _APPROVED_PRS.get(pr)
        if info and info["status"] == "approved" and not info["merged"]:
            return pr
    return ""

def merge_pr(pr_number: str) -> None:
    """Mark the PR as merged (simulation)."""
    if pr_number in _APPROVED_PRS:
        _APPROVED_PRS[pr_number]["merged"] = True

def abrir_novo_pr(pr_numbers: List[str]) -> str:
    """Simulate opening a new PR and return its identifier."""
    new_pr = f"#new_{len(_APPROVED_PRS)+1}"
    _APPROVED_PRS[new_pr] = {"status": "open", "merged": False}
    return new_pr

def guardar_licao_antes_de_abrir_pr(licao: str, pr_numbers: List[str]) -> str:
    """
    Guarda a lição aprendida e decide se abre um PR novo ou faz merge
    de um PR já aprovado.
    Retorna o número do PR que foi usado (mergeado ou criado).
    """
    # Persiste a lição
    registrar_licao("memoria/licoes.json", licao)

    # Verifica PR aprovado pendente
    pr_para_merge = is_approved_pr_pending(pr_numbers)
    if pr_para_merge:
        merge_pr(pr_para_merge)
        return pr_para_merge

    # Caso contrário, abre novo PR
    novo = abrir_novo_pr(pr_numbers)
    return novo

def reconhecer_chamada(frase: str) -> bool:
    """
    Aceita chamadas no formato:
    '<nome>, primeira missão: investigue'
    onde <nome> pode ser Zeus, Muse, Manos ou Toqi (case‑insensitive).
    """
    frase = frase.strip()
    partes = frase.split(",", 1)
    if len(partes) != 2:
        return False
    nome, resto = partes[0].strip().lower(), partes[1].strip().lower()
    if nome not in {"zeus", "muse", "manos", "toqi"}:
        return False
    return resto == "primeira missão: investigue"
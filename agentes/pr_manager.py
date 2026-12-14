import json
import os
from typing import List, Dict

# Simulação simples de um repositório de PRs em memória
PR_DB_PATH = os.path.join(os.path.dirname(__file__), "..", "memoria", "pr_db.json")

def _load_pr_db() -> List[Dict]:
    if not os.path.exists(PR_DB_PATH):
        return []
    with open(PR_DB_PATH, "r", encoding="utf-8") as f:
        return json.load(f)

def _save_pr_db(prs: List[Dict]) -> None:
    os.makedirs(os.path.dirname(PR_DB_PATH), exist_ok=True)
    with open(PR_DB_PATH, "w", encoding="utf-8") as f:
        json.dump(prs, f, ensure_ascii=False, indent=2)

def registrar_pr(numero: int, aprovado: bool, mergeado: bool = False) -> None:
    """Registra ou atualiza um PR na base simulada.

    Args:
        numero: Identificador numérico do PR.
        aprovado: Se o PR foi aprovado na revisão.
        mergeado: Se o PR já foi mergeado.
    """
    prs = _load_pr_db()
    for pr in prs:
        if pr["numero"] == numero:
            pr.update({"aprovado": aprovado, "mergeado": mergeado})
            break
    else:
        prs.append({"numero": numero, "aprovado": aprovado, "mergeado": mergeado})
    _save_pr_db(prs)

def encontrar_pr_aprovado_pendente() -> int:
    """Retorna o número do primeiro PR aprovado que ainda não foi mergeado.
    Levanta ValueError se não houver nenhum.
    """
    for pr in _load_pr_db():
        if pr["aprovado"] and not pr["mergeado"]:
            return pr["numero"]
    raise ValueError("Nenhum PR aprovado pendente de merge encontrado.")

def merge_pr(numero: int) -> None:
    """Marca o PR como mergeado.

    Raises:
        ValueError: Se o PR não existir ou já estiver mergeado.
    """
    prs = _load_pr_db()
    for pr in prs:
        if pr["numero"] == numero:
            if pr["mergeado"]:
                raise ValueError(f"PR #{numero} já está mergeado.")
            pr["mergeado"] = True
            _save_pr_db(prs)
            return
    raise ValueError(f"PR #{numero} não encontrado.")

def processar_merge_automatico() -> str:
    """Processa o fluxo descrito na lição: verifica PR aprovado e faz merge.
    Retorna mensagem de sucesso ou erro.
    """
    try:
        pr_num = encontrar_pr_aprovado_pendente()
        merge_pr(pr_num)
        return f"PR #{pr_num} mergeado com sucesso."
    except ValueError as e:
        return str(e)

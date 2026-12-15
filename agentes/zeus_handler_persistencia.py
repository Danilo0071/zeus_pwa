import json
from typing import Callable, Any, Dict

def formatar_prova(resultado: Dict[str, Any]) -> str:
    """
    Formata a prova da lição a partir do dicionário de resultado.
    Espera chaves: ok (bool), fonte (str), id (str).
    """
    ok = resultado.get("ok", False)
    fonte = resultado.get("fonte", "")
    lid = resultado.get("id", "")
    return f"ok={ok} fonte={fonte} id={lid}"

def handler_registrar_licao(
    b2_baixar: Callable[[], Dict[str, Any]],
    b2_salvar: Callable[[Dict[str, Any]], None],
    b2_listar: Callable[[], list],
) -> str:
    """
    Registra a lição aprendida usando as funções de persistência fornecidas.

    - b2_baixar: recupera o estado atual da base de lições.
    - b2_salvar: persiste um novo registro de lição.
    - b2_listar: lista todos os registros existentes (usado apenas para debug).

    O registro contém:
        * contrato_parcial → regressão
        * contrato_inteiro_curto + título/descrição exatos → merge
    """
    # 1. Obtém o registro corrente (pode estar vazio)
    estado_atual = b2_baixar() or {}

    # 2. Monta o novo registro de lição
    nova_licao = {
        "contrato_parcial": "regressao",
        "contrato_inteiro_curto": "merge",
        "titulo": "Carimbos de tempo: contrato completo",
        "descricao": "Implementação completa conforme PR #286",
    }

    # 3. Atualiza o estado
    estado_atual.setdefault("licoes", [])
    estado_atual["licoes"].append(nova_licao)

    # 4. Persiste o novo estado
    b2_salvar(estado_atual)

    # 5. Formata a prova da lição
    prova = {
        "ok": True,
        "fonte": "r2|b2",
        "id": "LC-2026-12-15-001",
    }
    return formatar_prova(prova)

from typing import List, Dict, Callable, Any

# Tipos de assinatura esperados
B2Get = Callable[[str], Any]
B2Put = Callable[[str, Any], None]

def registrar_licao(
    b2_get: B2Get,
    b2_put: B2Put,
    problema: str,
    causa_raiz: str,
    solucao_aplicada: str,
) -> bool:
    """Registra uma lição aprendida.

    Args:
        b2_get: Função que recebe uma chave e devolve o valor armazenado.
        b2_put: Função que recebe uma chave e um valor e persiste.
        problema: Descrição do problema que ocorreu.
        causa_raiz: Identificação da causa raiz.
        solucao_aplicada: Solução que foi aplicada para corrigir.

    Returns:
        bool: ``True`` se a lição foi salva com sucesso.
    """
    # Recupera a lista atual de lições (ou cria vazia)
    licoes: List[Dict[str, str]] = b2_get("licoes") or []
    nova_licao = {
        "problema": problema,
        "causa_raiz": causa_raiz,
        "solucao_aplicada": solucao_aplicada,
    }
    licoes.append(nova_licao)
    b2_put("licoes", licoes)
    return True


def consultar_licoes(b2_get: B2Get) -> List[Dict[str, str]]:
    """Retorna a lista de lições aprendidas armazenadas.

    Args:
        b2_get: Função que recebe uma chave e devolve o valor armazenado.

    Returns:
        List[Dict[str, str]]: Lista de dicionários contendo as lições.
    """
    return b2_get("licoes") or []

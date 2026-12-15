'''
Módulo de validação de propostas de diff para o agente Zeus.

Fornece:
- validar_proposta(diff_texto: str, funcoes_main: set[str]) -> list[str]
  Retorna lista vazia se a proposta está aprovada, ou mensagens de violação.
- registrar_prova(diff_texto: str) -> None
  Usa o handler real `handler_registrar_licao` para persistir a lição.
'''

import re
from typing import List, Set


def _detect_deletion_of_existing_functions(diff: str, funcoes_main: Set[str]) -> List[str]:
    """Detecta linhas de remoção de definição de função que constam em funcoes_main."""
    violacoes = []
    # procura linhas que começam com '-' seguido de optional whitespace e 'def nome('
    for line in diff.splitlines():
        if line.startswith('-'):
            # remove o sinal de menos e verifica se é definição de função
            stripped = line[1:]
            match = re.match(r"\s*def\s+([a-zA-Z_][a-zA-Z0-9_]*)\s*\(", stripped)
            if match:
                nome = match.group(1)
                if nome in funcoes_main:
                    violacoes.append(
                        f"Remoção da função existente '{nome}' detectada no diff."
                    )
    return violacoes


def _detect_fake_persistence(diff: str) -> List[str]:
    """Detecta uso de dicionário ou JSON local como “persistência”."""
    violacoes = []
    # Busca atribuição a variável que parece armazenar lições
    if re.search(r"\b_?licoes\s*=\s*[{[]", diff):
        violacoes.append(
            "Persistência falsa encontrada: atribuição a dict/_licoes no diff."
        )
    # Busca uso de json.dumps/loads sem chamada ao handler real
    if re.search(r"\bjson\.(loads|dumps)\s*\(", diff):
        violacoes.append(
            "Uso de JSON local como prova sem validação pelo handler real."
        )
    return violacoes


def _detect_mock_ok(diff: str) -> List[str]:
    """Detecta atribuição direta de ok=True ou variável mock_ok."""
    violacoes = []
    if re.search(r"\bok\s*=\s*True\b", diff):
        violacoes.append("Prova mockada encontrada: atribuição direta de ok=True.")
    if re.search(r"\bmock_ok\b", diff):
        violacoes.append("Prova mockada encontrada: presença de variável mock_ok.")
    return violacoes


def validar_proposta(diff_texto: str, funcoes_main: Set[str]) -> List[str]:
    """
    Valida a proposta de mudança (diff) de acordo com as regras de revisão.

    Parameters
    ----------
    diff_texto: str
        Texto completo do diff (formato unificado).
    funcoes_main: set[str]
        Conjunto de nomes de funções que já existem na implementação principal.

    Returns
    -------
    list[str]
        Lista de mensagens de violação. Lista vazia indica aprovação.
    """
    violacoes: List[str] = []
    violacoes.extend(_detect_deletion_of_existing_functions(diff_texto, funcoes_main))
    violacoes.extend(_detect_fake_persistence(diff_texto))
    violacoes.extend(_detect_mock_ok(diff_texto))
    return violacoes


def registrar_prova(diff_texto: str) -> None:
    """
    Registra a lição da reprovação usando o handler real.

    O handler esperado tem a assinatura:
        handler_registrar_licao(conteudo: str) -> str
    onde o retorno é o ID da lição registrada.
    """
    try:
        from agentes.handler_real import handler_registrar_licao  # type: ignore
    except Exception:
        # Handler não disponível no ambiente de teste; nada a fazer.
        return

    conteudo = f"Reprovação de proposta de diff:\n{diff_texto}"
    try:
        handler_registrar_licao(conteudo)
    except Exception:
        # Falha ao registrar não deve interromper a validação.
        pass

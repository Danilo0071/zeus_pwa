'''Módulo canônico para o Item 8 – validação de proveniência e envio.

Este módulo contém apenas lógica de negócio pura, sem acesso a disco, rede ou
segredos. Ele recebe um dicionário de entrada, verifica se a fonte declarada
coincide com a fonte esperada e, em caso positivo, simula um envio retornando
um status de sucesso. Caso a fonte diverja, ou se houver falha simulada antes
do envio, um erro estruturado é retornado.

A API pública exposta é a função ``process_item8`` que devolve um dicionário
com as chaves ``status`` (``'ok'`` ou ``'error'``) e ``detail`` contendo
informações adicionais.
''' 

from __future__ import annotations

type DataDict = dict[str, str | int | float]

EXPECTED_SOURCE = "B2"  # fonte canônica esperada para o item 8


def _validate_source(data: DataDict) -> None:
    """Levanta ``ValueError`` se a fonte divergir da esperada.

    Args:
        data: Dicionário contendo ao menos a chave ``'source'``.
    """
    source = data.get("source")
    if source != EXPECTED_SOURCE:
        raise ValueError(
            f"fonte divergente: esperado '{EXPECTED_SOURCE}', obtido '{source}'"
        )


def _simulate_send(data: DataDict) -> None:
    """Simula o envio de ``data``.

    Para fins de teste, a chave ``'force_fail'`` pode ser usada para provocar
    uma falha antes do envio.
    """
    if data.get("force_fail"):
        raise RuntimeError("falha simulada antes do envio")
    # aqui estaria a lógica real de envio (ex.: chamada HTTP). Como o objetivo
    # é manter o módulo livre de efeitos colaterais, nada é feito.


def process_item8(data: DataDict) -> dict[str, str]:
    """Processa o Item 8.

    - Verifica a proveniência (fonte).
    - Simula falha pré‑envio se solicitado.
    - Retorna um dicionário de resultado.

    Returns:
        dict: ``{'status': 'ok', 'detail': 'enviado'}`` em caso de sucesso ou
        ``{'status': 'error', 'detail': <mensagem>}`` em caso de erro.
    """
    try:
        _validate_source(data)
        _simulate_send(data)
    except (ValueError, RuntimeError) as exc:
        return {"status": "error", "detail": str(exc)}
    return {"status": "ok", "detail": "enviado"}

__all__ = ["process_item8"]

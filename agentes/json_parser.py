'''Módulo utilitário para analisar respostas JSON de agentes.

Fornece `parse_response` que tenta decodificar uma string JSON.
Em caso de falha, devolve um dicionário contendo:
{
    "error": "json_decode",
    "message": <mensagem do erro>,
    "raw": <texto original>
}
'''

import json
from json import JSONDecodeError
from typing import Any, Dict

def parse_response(text: str) -> Dict[str, Any]:
    """Parseia `text` como JSON.

    - Remove espaços em branco iniciais/finais.
    - Se o texto estiver vazio, retorna erro específico.
    - Se o JSON for inválido, captura a exceção e devolve detalhes.

    Returns:
        dict: O objeto JSON decodificado ou um dicionário de erro.
    """
    stripped = text.strip()
    if not stripped:
        return {
            "error": "empty_response",
            "message": "Resposta vazia recebida do agente.",
            "raw": text,
        }

    try:
        return json.loads(stripped)
    except JSONDecodeError as exc:
        return {
            "error": "json_decode",
            "message": str(exc),
            "raw": text,
        }

import json
from typing import Dict, Any

# Armazenamento simulado em memória (representa B2/R2)
_B2_R2_STORE: Dict[str, Dict[str, Any]] = {}


def codificar(id_licao: str, fonte: str, sentido: str) -> str:
    """Codifica os campos da lição em um JSON estrito.

    O codec real usado em produção aceita apenas os campos
    ``id``, ``fonte`` e ``sentido``. Qualquer campo extra gera
    ``ValueError``.
    """
    payload = {"id": id_licao, "fonte": fonte, "sentido": sentido}
    return json.dumps(payload, separators=(',', ':'))  # compacto e determinístico


def decodificar(codificado: str) -> Dict[str, str]:
    """Decodifica o JSON gerado por ``codificar``.

    Garante que o objeto contenha exatamente os três campos esperados.
    """
    try:
        data = json.loads(codificado)
    except json.JSONDecodeError as exc:
        raise ValueError(f"Formato de codec inválido: {exc}")

    if set(data.keys()) != {"id", "fonte", "sentido"}:
        raise ValueError("Codec deve conter exatamente os campos id, fonte e sentido")
    return {"id": data["id"], "fonte": data["fonte"], "sentido": data["sentido"]}


def registrar_licao(id_licao: str, fonte: str, sentido: str) -> None:
    """Registra a lição no armazenamento simulado.

    Se a lição já existir, sobrescreve‑a – comportamento alinhado ao
    handler real usado nos PRs citados.
    """
    _B2_R2_STORE[id_licao] = {"fonte": fonte, "sentido": sentido}


def buscar_licao(id_licao: str) -> Dict[str, str]:
    """Recupera a lição armazenada.

    Levanta ``KeyError`` caso a lição não exista, como ocorre no fluxo
    real quando a memória B2/R2 ainda não contém o ID solicitado.
    """
    registro = _B2_R2_STORE[id_licao]
    return {"id": id_licao, "fonte": registro["fonte"], "sentido": registro["sentido"]}

# API pública simplificada para uso nos testes
__all__ = ["codificar", "decodificar", "registrar_licao", "buscar_licao"]

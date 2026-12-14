'''Módulo para buscar e registrar lições Neuralese.

Utiliza o handler real definido em ``agentes/zeus_handler_persistencia.py`` para
persistir a lição encontrada.
'''

import json
import uuid
from pathlib import Path
from typing import Any, Dict

# Importa o handler real que já está no repositório.
try:
    from agentes.zeus_handler_persistencia import registrar_licao_real
except ImportError as exc:  # pragma: no cover
    raise ImportError(
        "O handler 'registrar_licao_real' não está disponível. "
        "Certifique‑se de que 'agentes/zeus_handler_persistencia.py' existe."
    ) from exc


def _carregar_memoria(caminho: Path) -> Dict[str, Any]:
    """Carrega o arquivo JSON que representa a memória B2/R2.

    O formato esperado é um dicionário onde a chave é o ``id`` da lição e o
    valor contém os campos ``texto`` e ``fonte``.
    """
    if not caminho.is_file():
        raise FileNotFoundError(f"Memória não encontrada em {caminho}")
    with caminho.open("r", encoding="utf-8") as f:
        return json.load(f)


def buscar_licao_por_id(licao_id: str, memoria_path: Path) -> Dict[str, Any]:
    """Retorna a lição com ``licao_id`` da memória.

    Levanta ``KeyError`` se o ID não existir.
    """
    memoria = _carregar_memoria(memoria_path)
    return memoria[licao_id]


def registrar_licao_neuralese(
    licao_id: str,
    memoria_path: Path,
    fonte: str = "B2/R2",
) -> Dict[str, Any]:
    """Busca a lição na memória e a registra usando o handler real.

    O handler ``registrar_licao_real`` grava a lição e devolve um dicionário
    contendo ``ok`` (bool) e ``id`` (UUID). Esta função devolve o mesmo
    dicionário, acrescentando o campo ``licao_id_original`` para rastreamento.
    """
    licao = buscar_licao_por_id(licao_id, memoria_path)
    texto = licao.get("texto", "")
    # O handler espera (texto, fonte) e gera um UUID interno.
    resultado = registrar_licao_real(texto, fonte)
    # Enriquecer o retorno para auditoria.
    resultado["licao_id_original"] = licao_id
    return resultado

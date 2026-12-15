import json
from pathlib import Path
from typing import Dict, Any

# Caminho onde a lição da cerca será armazenada. O arquivo fica ao lado deste módulo.
_LESSON_PATH = Path(__file__).with_name("cerca_lesson.json")


def salvar_licao_cerca(licao: Dict[str, Any]) -> None:
    """Salva a lição da cerca em disco.

    O dicionário deve conter, no mínimo, as chaves ``B2`` e ``R2``.
    O conteúdo é gravado em JSON indentado para facilitar a inspeção.
    """
    # ``ensure_ascii=False`` preserva caracteres Unicode, ``indent=2`` deixa o arquivo legível.
    _LESSON_PATH.write_text(json.dumps(licao, ensure_ascii=False, indent=2), encoding="utf-8")


def ler_licao_cerca() -> Dict[str, Any]:
    """Lê a lição da cerca salva anteriormente.

    Levanta ``FileNotFoundError`` caso o arquivo ainda não exista.
    """
    return json.loads(_LESSON_PATH.read_text(encoding="utf-8"))


def obter_ok_fonte_id(licao: Dict[str, Any]) -> Dict[str, Any]:
    """Retorna um dicionário contendo ``ok``, ``fonte`` e ``id``.

    - ``ok``  : ``bool`` – True se ``B2`` >= 100 e ``R2`` <= 200 (exemplo de regra de negócio).
    - ``fonte``: valor original da chave ``fonte`` se existir, senão ``None``.
    - ``id``   : valor original da chave ``id`` se existir, senão ``None``.
    """
    ok = bool(licao.get("B2", 0) >= 100 and licao.get("R2", 0) <= 200)
    return {"ok": ok, "fonte": licao.get("fonte"), "id": licao.get("id")}

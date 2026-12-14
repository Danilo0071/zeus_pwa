'''Módulo responsável por registrar lições aprendidas de forma persistente.'''

import json
import uuid
from pathlib import Path
from typing import Dict

# Arquivo onde as lições são armazenadas
_DATA_FILE = Path(__file__).with_name("licoes.json")

def _carregar_licoes() -> list:
    if _DATA_FILE.is_file():
        try:
            return json.loads(_DATA_FILE.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return []
    return []

def _salvar_licoes(licoes: list) -> None:
    _DATA_FILE.write_text(json.dumps(licoes, ensure_ascii=False, indent=2), encoding="utf-8")

def registrar_licao_real(texto: str, fonte: str) -> Dict[str, object]:
    """Registra a lição e devolve um dicionário de prova.

    Retorna:
        dict com as chaves:
            - ok (bool): sempre True quando a gravação ocorre.
            - id (str): UUID da lição.
            - fonte (str): origem informada.
            - texto (str): conteúdo da lição.
    """
    licao_id = str(uuid.uuid4())
    registro = {
        "id": licao_id,
        "texto": texto,
        "fonte": fonte,
        "ok": True,
    }
    licoes = _carregar_licoes()
    licoes.append(registro)
    _salvar_licoes(licoes)
    return {"ok": True, "id": licao_id, "fonte": fonte, "texto": texto}

'''Memória durável seletiva com proveniência.

O módulo oferece uma classe simples ``DurableMemory`` que armazena
entradas de forma persistente em um arquivo JSON. Cada entrada contém o
conteúdo, um timestamp e uma origem (proveniência) opcional.
''' 

import json
import os
import time
from typing import Any, Dict, List, Optional

class DurableMemory:
    """Armazena mensagens de forma durável com proveniência.

    O arquivo de armazenamento padrão é ``memory_store.json`` na raiz do
    projeto. O método ``add`` permite registrar a origem da informação (por
    exemplo, ``"web"``, ``"user"`` ou ``"agent"``). O método ``query`` devolve
    todas as entradas que correspondam a um filtro de proveniência.
    """

    def __init__(self, path: str = "memory_store.json"):
        self.path = path
        if not os.path.exists(self.path):
            with open(self.path, "w", encoding="utf-8") as f:
                json.dump([], f)

    def _load(self) -> List[Dict[str, Any]]:
        with open(self.path, "r", encoding="utf-8") as f:
            return json.load(f)

    def _save(self, data: List[Dict[str, Any]]) -> None:
        with open(self.path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)

    def add(self, content: str, provenance: Optional[str] = None) -> None:
        entry = {
            "timestamp": time.time(),
            "content": content,
            "provenance": provenance,
        }
        data = self._load()
        data.append(entry)
        self._save(data)

    def query(self, provenance: Optional[str] = None) -> List[Dict[str, Any]]:
        data = self._load()
        if provenance is None:
            return data
        return [e for e in data if e.get("provenance") == provenance]

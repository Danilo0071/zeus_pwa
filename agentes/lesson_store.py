import json
from pathlib import Path
from typing import Any, Dict


class LessonStore:
    """Armazena lições em um arquivo JSON dentro do diretório ``agentes``.

    O arquivo padrão é ``lesson_store.json`` e será criado ao lado deste módulo.
    """

    def __init__(self, filename: str = "lesson_store.json") -> None:
        # O caminho absoluto do arquivo de armazenamento, ao lado deste módulo.
        self._path: Path = Path(__file__).with_name(filename)

    def salvar(self, dados: Dict[str, Any]) -> None:
        """Salva o dicionário ``dados`` no arquivo JSON.

        O conteúdo é escrito com ``ensure_ascii=False`` para preservar caracteres
        Unicode e com indentação de 2 espaços para facilitar a leitura.
        """
        self._path.write_text(
            json.dumps(dados, ensure_ascii=False, indent=2), encoding="utf-8"
        )

    def ler(self) -> Dict[str, Any]:
        """Lê e devolve o conteúdo do arquivo JSON.

        Caso o arquivo ainda não exista, retorna um dicionário vazio.
        """
        if not self._path.exists():
            return {}
        return json.loads(self._path.read_text(encoding="utf-8"))

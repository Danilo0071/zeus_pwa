import json
from pathlib import Path
from typing import Any, Dict

def save_data(file_path: Path, data: Dict[str, Any]) -> None:
    """Grava *data* em *file_path* usando JSON.

    O arquivo é escrito de forma segura: primeiro cria um arquivo temporário
    ao lado e, ao final, o renomeia para o destino, garantindo que o conteúdo
    não fique corrompido caso a escrita falhe.
    """
    file_path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = file_path.with_suffix('.tmp')
    with temp_path.open('w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    temp_path.replace(file_path)

def load_data(file_path: Path) -> Dict[str, Any]:
    """Lê e devolve o JSON armazenado em *file_path*.

    Levanta ``FileNotFoundError`` se o arquivo não existir.
    """
    with file_path.open('r', encoding='utf-8') as f:
        return json.load(f)

# Exemplo de uso rápido (não executado em produção)
if __name__ == "__main__":
    demo_path = Path('data/demo.json')
    demo_content = {"msg": "Olá Zeus", "valor": 42}
    save_data(demo_path, demo_content)
    print(load_data(demo_path))

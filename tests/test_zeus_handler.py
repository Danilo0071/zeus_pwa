import json
import shutil
from pathlib import Path
import tempfile

from agentes.zeus_handler import save_data, load_data

def test_save_and_load_roundtrip():
    # Cria um diretório temporário isolado
    with tempfile.TemporaryDirectory() as tmp_dir:
        base = Path(tmp_dir)
        file_path = base / 'persist.json'
        payload = {
            "texto": "teste de persistência",
            "numero": 123,
            "lista": [1, 2, 3],
            "dict": {"a": True, "b": None}
        }
        # Salva
        save_data(file_path, payload)
        # Verifica que o arquivo foi criado
        assert file_path.is_file()
        # Lê de volta
        loaded = load_data(file_path)
        # O conteúdo deve ser idêntico ao original
        assert loaded == payload
        # Garante que o JSON está bem‑formado (opcional)
        file_path.read_text(encoding='utf-8')  # não levanta exceção

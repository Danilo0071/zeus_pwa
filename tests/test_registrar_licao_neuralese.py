import json
import tempfile
from pathlib import Path

import pytest

from agentes.registrar_licao_neuralese import registrar_licao_neuralese


# Mock do handler real para não tocar no banco real.
@pytest.fixture(autouse=True)
def mock_handler(monkeypatch):
    def fake_registrar_licao_real(texto, fonte):
        # Simula gravação bem‑sucedida retornando ok=True e um UUID fixo.
        return {"ok": True, "id": "00000000-0000-0000-0000-000000000000"}

    monkeypatch.setattr(
        "agentes.registrar_licao_neuralese.registrar_licao_real",
        fake_registrar_licao_real,
    )


def test_registrar_licao_neuralese_sucesso():
    # Cria memória temporária com uma lição de exemplo.
    memoria = {
        "LC-20261214-195050-F226": {
            "texto": "Exemplo de conteúdo da lição Neuralese.",
            "fonte": "B2/R2",
        }
    }

    with tempfile.TemporaryDirectory() as tmpdir:
        caminho = Path(tmpdir) / "memoria.json"
        caminho.write_text(json.dumps(memoria), encoding="utf-8")

        resultado = registrar_licao_neuralese(
            "LC-20261214-195050-F226", caminho, fonte="B2/R2"
        )
        assert resultado["ok"] is True
        assert resultado["licao_id_original"] == "LC-20261214-195050-F226"
        assert resultado["id"] == "00000000-0000-0000-0000-000000000000"

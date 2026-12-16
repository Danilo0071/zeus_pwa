import pathlib
APP = pathlib.Path(__file__).resolve().parents[1] / "app.py"
SRC = APP.read_text(encoding="utf-8")

def test_sem_ruview_no_app():
    assert "ruview" not in SRC.lower()
    assert "visao_combinada" not in SRC
    assert "zeus_visao_combinada" not in SRC

def test_cameras_reais_mantidas():
    assert "zeus_camera_celular" in SRC
    assert "zeus_camera_ip" in SRC
    assert "Câmera do celular (item 32)" in SRC
    assert "Câmera IP ao vivo (item 32)" in SRC

def test_item1_factual_intacto():
    assert "zeus_factual" in SRC
    assert "Factual com fonte" in SRC

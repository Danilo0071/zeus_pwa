import pathlib
ROOT = pathlib.Path(__file__).resolve().parents[1]
JS = (ROOT / "zeus-interface.js").read_text(encoding="utf-8")

def test_sem_wifi_no_menu():
    # Item 32 (Wi-Fi) dispensado pelo Danilo em 17/12: sem botão/painel Wi-Fi.
    for token in ["zi-wifi", "zi-painel-wifi", "ZeusWifi", "varrerRede"]:
        assert token not in JS, token

def test_conectores_sem_status_falso():
    assert "zi-conectores" in JS and "zi-painel-conectores" in JS
    assert "Status real" in JS and "sem mostrar segredo" in JS
    assert "já está conectada" not in JS.lower()

if __name__ == "__main__":
    test_sem_wifi_no_menu()
    test_conectores_sem_status_falso()
    print("2/2 PASS")

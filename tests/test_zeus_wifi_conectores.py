import pathlib
ROOT = pathlib.Path(__file__).resolve().parents[1]
JS = (ROOT / "zeus-interface.js").read_text(encoding="utf-8")

def test_wifi_e_conectores_dentro_do_menu():
    for token in ["zi-conectores", "zi-wifi", "zi-painel-conectores",
                  "zi-painel-wifi", "Varrer rede", "Slack (#zeus)",
                  "menu.appendChild(conectores)", "menu.appendChild(wifi)"]:
        assert token in JS, token

def test_anteninha_funcional_e_limite_honesto_ios():
    for token in ["navigator.onLine", "navigator.connection",
                  "effectiveType", "downlink", "classificarLatencia",
                  "validarAlvo", "varrerRede", "testarAlvo",
                  "não lista SSIDs", "AbortController"]:
        assert token in JS, token
    # sem segredo e sem varredura de rede alheia embutida
    for proibido in ["SLACK_BOT_TOKEN", "TELEGRAM_BOT_TOKEN",
                     "192.168.0.0/24", "portScan"]:
        assert proibido not in JS, proibido

def test_conectores_sem_status_falso():
    assert "Status real" in JS and "sem mostrar segredo" in JS
    assert "já está conectada" not in JS.lower()

if __name__ == "__main__":
    test_wifi_e_conectores_dentro_do_menu()
    test_anteninha_funcional_e_limite_honesto_ios()
    test_conectores_sem_status_falso()
    print("3/3 PASS")

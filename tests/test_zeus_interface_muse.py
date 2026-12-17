import pathlib
ROOT = pathlib.Path(__file__).resolve().parents[1]

def test_casca_barra_inferior_e_dois_pontinhos():
    js = (ROOT / "zeus-interface.js").read_text()
    for token in ["zi-bar", "zi-dots", "zi-input", "zi-mic", "zi-voz", "zi-send",
                  "zi-drawer", "zi-spotify", "zi-chave", "Spotify", "Teste de chave"]:
        assert token in js, token
    # monte de interface antiga escondido
    assert "#cel-open,#voz-bg-open,#voz-bg-status{display:none!important}" in js
    html = (ROOT / "zeus-app.html").read_text()
    assert "zeus-interface.js" in html

def test_menu_spotify_conectores_wifi_e_teste_chave():
    # Danilo 17/12: Conectores e Wi-Fi dentro do menu (=), nada solto.
    js = (ROOT / "zeus-interface.js").read_text()
    assert js.count('className = "zi-item"') == 4

def test_nativo_mesma_interface():
    swift = (ROOT / "ios/Zeus/Sources/ContentView.swift").read_text()
    for token in ["ellipsis.vertical", "barraInferior", "lateral",
                  "Spotify", "Teste de chave", "mic", "phone"]:
        assert token in swift, token
    voz = (ROOT / "ios/Zeus/Sources/VozZeus.swift").read_text()
    assert "func enviar(texto:" in voz

if __name__ == "__main__":
    test_casca_barra_inferior_e_dois_pontinhos()
    test_menu_spotify_conectores_wifi_e_teste_chave()
    test_nativo_mesma_interface()
    print("3/3 PASS")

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

def test_menu_spotify_conectores_e_teste_chave_sem_wifi():
    # Danilo 17/12 20:11: item 32/Wi-Fi removido; Conectores fica no menu.
    js = (ROOT / "zeus-interface.js").read_text()
    assert js.count('className = "zi-item"') == 3
    assert "zi-wifi" not in js and "ZeusWifi" not in js
    assert "zi-conectores" in js

def test_nativo_mesma_interface():
    # A tela nativa hospeda a prévia aprovada em WKWebView; o menu fica no HTML.
    swift = (ROOT / "ios/Zeus/Sources/ContentView.swift").read_text()
    for token in ["PreviaZeus(voz: voz).ignoresSafeArea()",
                  "struct PreviaZeus: UIViewRepresentable",
                  "WKWebViewConfiguration()", "web.load(req)",
                  "['phoneBtn','micBtn']",
                  "window.webkit.messageHandlers.zeus.postMessage"]:
        assert token in swift, token
    voz = (ROOT / "ios/Zeus/Sources/VozZeus.swift").read_text()
    assert "func enviar(texto:" in voz

if __name__ == "__main__":
    test_casca_barra_inferior_e_dois_pontinhos()
    test_menu_spotify_conectores_e_teste_chave_sem_wifi()
    test_nativo_mesma_interface()
    print("3/3 PASS")

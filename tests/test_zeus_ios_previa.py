from pathlib import Path
R = Path(__file__).resolve().parents[1]
def test_previa_embutida_e_ponte_voz():
    cv = (R/"ios/Zeus/Sources/ContentView.swift").read_text()
    assert "WKWebView" in cv and "preview" in cv
    assert "phoneBtn" in cv and "micBtn" in cv and "zeusNativo" in cv
    voz = (R/"ios/Zeus/Sources/VozZeus.swift").read_text()
    assert "aoOuvir" in voz and "aoResponder" in voz and "barge-in" in voz
    html = (R/"ios/Zeus/Resources/preview/index.html").read_text(errors="ignore")
    assert 'id="phoneBtn"' in html and 'id="composer"' in html
    assert "data:image/webp;base64," in html
    yml = (R/"ios/project.yml").read_text()
    assert "Resources/preview/index.html" in yml

from pathlib import Path
R = Path(__file__).resolve().parents[1]
def test_previa_embutida_e_ponte_voz():
    cv = (R/"ios/Zeus/Sources/ContentView.swift").read_text()
    assert "WKWebView" in cv and "preview" in cv
    assert "phoneBtn" in cv and "micBtn" in cv and "zeusNativo" in cv
    voz = (R/"ios/Zeus/Sources/VozZeus.swift").read_text()
    assert "aoOuvir" in voz and "aoResponder" in voz and "barge-in" in voz
    html = (R/"ios/Zeus/Sources/preview.html").read_text(errors="ignore")
    assert 'id="phoneBtn"' in html and 'id="composer"' in html
    assert "data:image/webp;base64," in html
    yml = (R/"ios/project.yml").read_text()
    assert "Zeus/Sources" in yml

def test_remoto_com_fallback_e_icone():
    cv=(R/"ios/Zeus/Sources/ContentView.swift").read_text()
    assert "danilo0071.github.io/zeus_pwa/zeus-previa.html" in cv
    assert "carregarLocal" in cv and "didFailProvisionalNavigation" in cv
    assert (R/"zeus-previa.html").exists()
    wf=(R/".github/workflows/build-zeus-ipa.yml").read_text()
    project=(R/"ios/project.yml").read_text()
    assert "xcodegen generate" in wf and "xcodebuild -project Zeus.xcodeproj" in wf
    assert "Zeus/Sources/preview.html" in project
    assert "AppIcon.appiconset/icon-1024.png" in project
    assert "ASSETCATALOG_COMPILER_APPICON_NAME: AppIcon" in project

def test_icone_real_no_appicon():
    import json
    cj = json.loads((R/"ios/Zeus/Assets.xcassets/AppIcon.appiconset/Contents.json").read_text())
    img = cj["images"][0]
    assert img["idiom"] == "universal" and img["platform"] == "ios" and img["size"] == "1024x1024"
    yml = (R/"ios/project.yml").read_text()
    assert "basedOnDependencyAnalysis: false" in yml
    assert "ENABLE_USER_SCRIPT_SANDBOXING: NO" in yml
    assert "set -eu" in yml and "zeus-base" in yml

def test_avatar_centralizado_e_volume_maximo():
    for f in ["zeus-previa.html", "ios/Zeus/Sources/preview.html"]:
        h = (R/f).read_text(errors="ignore")
        assert "Avatar centralizado igual Muse" in h
        assert "object-fit:contain" in h and "205px" in h
        # comandos aprovados preservados
        assert 'id="phoneBtn"' in h and 'id="composer"' in h
    voz = (R/"ios/Zeus/Sources/VozZeus.swift").read_text()
    assert "fala.volume = volumeVoz" in voz
    assert "ajustarVolumeSePedido" in voz and "overrideOutputAudioPort(.speaker)" in voz

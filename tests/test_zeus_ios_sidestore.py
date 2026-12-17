from pathlib import Path
RAIZ = Path(__file__).resolve().parents[1]

def test_background_audio_declarado():
    y = (RAIZ / "ios/project.yml").read_text()
    assert "UIBackgroundModes: [audio]" in y
    assert "NSMicrophoneUsageDescription" in y
    assert "NSSpeechRecognitionUsageDescription" in y

def test_voz_background_e_wake_word():
    s = (RAIZ / "ios/Zeus/Sources/VozZeus.swift").read_text()
    assert ".playAndRecord" in s and "pt-BR" in s
    assert '"zeus"' in s and "pitchMultiplier = 0.72" in s

def test_workflow_gera_ipa_sem_assinatura():
    w = (RAIZ / ".github/workflows/build-zeus-ipa.yml").read_text()
    assert "macos" in w and "CODE_SIGNING_ALLOWED=NO" in w and "Zeus.ipa" in w

def test_guia_renovacao_7_dias():
    g = (RAIZ / "docs/GUIA_SIDESTORE_ZEUS.md").read_text()
    assert "7 dias" in g and "SideStore" in g and "Siri" in g

if __name__ == "__main__":
    for nome, fn in sorted(globals().items()):
        if nome.startswith("test_"):
            fn(); print("PASS", nome)

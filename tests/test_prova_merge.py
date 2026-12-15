import pathlib

def test_prova_merge_exists():
    path = pathlib.Path("docs/prova_merge_286.md")
    assert path.is_file()
    content = path.read_text()
    assert "PROVA-2026-12-15-001" in content
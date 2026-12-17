import importlib.util
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location(
    "zeus_avatar_conversa", ROOT / "agentes" / "zeus_avatar_conversa.py")
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


def test_voz_principal_masculina_grave_ptbr():
    assert mod.VOZ_NORMAL_PADRAO == "pt-BR-AntonioNeural"
    p = mod.prosodia_principal()
    assert p == {"pitch": "-16Hz", "rate": "-6%", "volume": "+0%"}
    assert re.fullmatch(r"[+-]\d+Hz", p["pitch"])
    assert re.fullmatch(r"[+-]\d+%", p["rate"])


def test_bravo_mais_grave_que_principal():
    principal = int(mod.prosodia_principal()["pitch"][:-2])
    for nivel in (1, 2):
        assert int(mod.prosodia_brava(nivel)["pitch"][:-2]) < principal


def test_app_e_telegram_usam_prosodia_principal():
    app = (ROOT / "app.py").read_text(encoding="utf-8")
    bot = (ROOT / "bot_telegram_loop.py").read_text(encoding="utf-8")
    assert 'PITCH_ATUAL = "-16Hz"' in app
    assert '0.94, 0.01, key="rate_sel"' in app
    assert '-16, 1, key="tom_sel"' in app
    assert 'rate="-6%", volume="+0%", pitch="-16Hz"' in bot
    assert 'ZEUS_VOZ_EDGE = "pt-BR-AntonioNeural"' in bot

import pathlib
BOT=(pathlib.Path(__file__).resolve().parents[1]/"bot_telegram_loop.py").read_text()
def test_heartbeat_sempre_posta():
    assert 'vigia_sugestao:heartbeat:%d' in BOT
    assert 'if not resumo.get("importante"):' not in BOT
    assert 'escaneados=%s analisados=%s mira=%s' in BOT

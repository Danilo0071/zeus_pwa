"""Servidor do app Zeus: Spotify + conectores ja com chave, via bot.

Roda no processo do bot (SERVER_PORT), thread separada, sem tocar trader.
Segredos ficam no env do bot; app autentica com ZEUS_APP_TOKEN guardado
so no aparelho (localStorage), nunca na pagina publica/GitHub.
Sem token/porta: fail-closed.
"""
import asyncio, json, os, threading
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

# id, nome, grupos de chaves (alternativas por grupo); () = publico
CATALOGO = (
    ("spotify", "Spotify", (("SPOTIFY_CLIENT_ID",), ("SPOTIFY_CLIENT_SECRET",), ("SPOTIFY_REFRESH_TOKEN",))),
    ("github", "GitHub", (("GITHUB_TOKEN", "GITHUB_API_KEY"),)),
    ("tavily", "Busca na web", (("TAVILY_API_KEY",),)),
    ("clima", "Clima", ()),
    ("relogio", "Relogio/data", ()),
    ("slack", "Slack", (("SLACK_BOT_TOKEN",),)),
    ("memoria_b2", "Memoria B2", (("B2_KEY_ID",), ("B2_APP_KEY", "B2_APPLICATION_KEY"), ("B2_BUCKET", "B2_BUCKET_NAME"))),
    ("r2", "Memoria R2", (("R2_ACCOUNT_ID",), ("R2_ACCESS_KEY_ID",), ("R2_SECRET_ACCESS_KEY",), ("R2_BUCKET",))),
    ("telegram", "Telegram", (("TELEGRAM_BOT_TOKEN",), ("TELEGRAM_CHAT_ID",))),
    ("binance_demo", "Binance demo", (("BINANCE_API_KEY", "BINANCE_KEY"), ("BINANCE_API_SECRET", "BINANCE_SECRET"))),
    ("gemini", "Gemini", (("GEMINI_API_KEY",),)),
    ("groq", "Groq", (("GROQ_API_KEY",),)),
)

def status_conectores(env=None):
    env = os.environ if env is None else env
    itens = []
    for cid, nome, grupos in CATALOGO:
        conectado = all(any(str(env.get(k, "")).strip() for k in g) for g in grupos)
        itens.append({"id": cid, "nome": nome, "conectado": bool(conectado)})
    return itens

def executar_comando(texto, spotify_comando=None):
    t = (texto or "").strip(); low = t.lower()
    if not t:
        return {"resposta": "Fala ai, Danilo.", "acao": None}
    if "conector" in low or "plugin" in low:
        ligados = [i["nome"] for i in status_conectores() if i["conectado"]]
        return {"resposta": "Conectados no servidor: " + ", ".join(ligados) + ".",
                "acao": "conectores", "conectores": status_conectores()}
    if "hora" in low or "data" in low or "relogio" in low or "rel\u00f3gio" in low:
        agora = datetime.now().astimezone()
        return {"resposta": agora.strftime("Agora sao %H:%M de %d/%m/%Y."), "acao": "relogio"}
    if "spotify" in low or low.startswith(("toca ", "pausa", "continua", "pula")):
        if spotify_comando is None:
            return {"resposta": "Spotify ainda nao ligado no servidor.", "acao": "spotify_sem_cliente"}
        if "pausa" in low: acao, arg = "pausar", ""
        elif "continua" in low: acao, arg = "continuar", ""
        elif "pula" in low or "proxima" in low or "pr\u00f3xima" in low: acao, arg = "proxima", ""
        elif "curtida" in low: acao, arg = "curtidas", ""
        elif "playlist" in low: acao, arg = "playlist", t
        elif "album" in low or "\u00e1lbum" in low: acao, arg = "album", t
        else: acao, arg = "tocar", t
        return {"resposta": str(spotify_comando(acao, arg)), "acao": "spotify_" + acao}
    return {"resposta": None, "acao": "previa"}

VOZ_JARVIS = "pt-BR-AntonioNeural"  # mesma voz grave dos clipes
PROSODIA_JARVIS = {"pitch": "-16Hz", "rate": "-6%", "volume": "+0%"}

def sintetizar_jarvis(texto):
    """Texto qualquer -> MP3 na voz unica Jarvis (Antonio grave).
    Sem fallback pra outra voz: falhou, levanta e o app usa clipe."""
    import edge_tts
    async def _gerar():
        partes = []
        com = edge_tts.Communicate((texto or "")[:1200], VOZ_JARVIS, **PROSODIA_JARVIS)
        async for pedaco in com.stream():
            if pedaco.get("type") == "audio":
                partes.append(pedaco["data"])
        return b"".join(partes)
    audio = asyncio.run(_gerar())
    if not audio:
        raise RuntimeError("tts vazio")
    return audio

def iniciar(spotify_comando=None, porta=None, token=None):
    token = (token or os.getenv("ZEUS_APP_TOKEN", "")).strip()
    porta = int(porta or os.getenv("SERVER_PORT") or 0)
    if not token or not porta:
        return None
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a): pass
        def _cors(self):
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Headers", "Content-Type, X-Zeus-Token")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        def do_OPTIONS(self):
            self.send_response(204); self._cors(); self.end_headers()
        def _auth(self):
            return self.headers.get("X-Zeus-Token") == token
        def _json(self, obj, code=200):
            out = json.dumps(obj).encode()
            self.send_response(code); self._cors()
            self.send_header("Content-Type", "application/json"); self.end_headers()
            self.wfile.write(out)
        def do_GET(self):
            if not self._auth():
                return self._json({"erro": "nao autorizado"}, 403)
            if self.path == "/conectores":
                return self._json({"conectores": status_conectores()})
            if self.path == "/saude":
                return self._json({"ok": True, "conectores": status_conectores()})
            return self._json({"erro": "rota"}, 404)
        def do_POST(self):
            if self.path not in ("/comando", "/tts") or not self._auth():
                return self._json({"erro": "nao autorizado"}, 403)
            n = int(self.headers.get("Content-Length") or 0)
            try: dados = json.loads(self.rfile.read(n) or b"{}")
            except Exception: dados = {}
            if self.path == "/tts":
                try:
                    audio = sintetizar_jarvis(dados.get("texto", ""))
                except Exception:
                    return self._json({"erro": "tts"}, 502)
                self.send_response(200); self._cors()
                self.send_header("Content-Type", "audio/mpeg")
                self.send_header("Content-Length", str(len(audio)))
                self.end_headers(); self.wfile.write(audio); return
            return self._json(executar_comando(dados.get("texto", ""), spotify_comando))
    srv = ThreadingHTTPServer(("0.0.0.0", porta), H)
    threading.Thread(target=srv.serve_forever, daemon=True, name="zeus-app").start()
    return srv

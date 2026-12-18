"""Servidor do app Zeus (iPhone): POST /comando {"texto": "..."}.

Roda no mesmo processo do bot (bot-hosting free: 1 porta, SERVER_PORT),
em thread separada, sem tocar no trader. Spotify usa o cliente ja
existente do bot (refresh token nos Secrets/env, nunca no app/GitHub).
Auth: ZEUS_APP_TOKEN no env; sem token configurado, fail-closed.
"""
import json, os, threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

def executar_comando(texto, spotify_comando=None):
    """Puro/testavel: devolve dict de resposta. spotify_comando(acao,arg)->str"""
    t = (texto or "").strip()
    low = t.lower()
    if not t:
        return {"resposta": "Fala aí, Danilo.", "acao": None}
    if "spotify" in low or low.startswith(("toca ", "pausa", "continua", "pula")):
        if spotify_comando is None:
            return {"resposta": "Spotify ainda não ligado no servidor.", "acao": "spotify_sem_cliente"}
        if "pausa" in low: acao, arg = "pausar", ""
        elif "continua" in low: acao, arg = "continuar", ""
        elif "pula" in low or "próxima" in low or "proxima" in low: acao, arg = "proxima", ""
        elif "curtida" in low: acao, arg = "curtidas", ""
        elif "playlist" in low: acao, arg = "playlist", t
        elif "álbum" in low or "album" in low: acao, arg = "album", t
        else: acao, arg = "tocar", t
        return {"resposta": str(spotify_comando(acao, arg)), "acao": "spotify_" + acao}
    return {"resposta": None, "acao": "previa"}  # previa responde igual validado

def iniciar(spotify_comando=None, porta=None):
    token = os.getenv("ZEUS_APP_TOKEN", "").strip()
    porta = int(porta or os.getenv("SERVER_PORT") or 0)
    if not token or not porta:
        return None  # fail-closed: sem token/porta nao abre
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a): pass
        def do_POST(self):
            if self.path != "/comando" or self.headers.get("X-Zeus-Token") != token:
                self.send_response(403); self.end_headers(); return
            n = int(self.headers.get("Content-Length") or 0)
            try: dados = json.loads(self.rfile.read(n) or b"{}")
            except Exception: dados = {}
            out = json.dumps(executar_comando(dados.get("texto", ""), spotify_comando)).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers(); self.wfile.write(out)
    srv = ThreadingHTTPServer(("0.0.0.0", porta), H)
    threading.Thread(target=srv.serve_forever, daemon=True, name="zeus-app").start()
    return srv

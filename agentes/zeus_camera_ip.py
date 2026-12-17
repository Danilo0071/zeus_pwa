"""Item 32 — Camera IP ao vivo no Zeus (Tailscale/MJPEG/snapshot/HLS).

O celular visualiza; quem alcanca a camera e o navegador dele. Com
Tailscale no iPhone, um endereco 100.x da tailnet (camera, PC ou
go2rtc na mesma tailnet) e alcancavel de qualquer Wi-Fi. Porem o app
Streamlit roda em HTTPS: navegador bloqueia http://100.x (mixed
content). Caminho que funciona de qualquer lugar: go2rtc/ponte na
tailnet publicado com HTTPS via `tailscale serve` (ou Funnel), e a
URL https://<maquina>.<tailnet>.ts.net/... colada aqui. RTSP puro
nao toca em navegador: precisa ponte go2rtc (HLS/WebRTC/MJPEG) ou
ffmpeg gerando HLS.

Config (secrets/env, nunca no codigo; senha nunca ecoada):
  CAMERA_IP_URL       snapshot/MJPEG/HLS (http/https) ou rtsp://...
  CAMERA_IP_TIPO      auto|snapshot|mjpeg|hls|rtsp (padrao auto)
  CAMERA_IP_USUARIO   opcional (Basic auth da camera/ponte)
  CAMERA_IP_SENHA     opcional
"""
import html
import ipaddress
import json
import os
import unicodedata
from urllib.parse import quote, urlparse, urlunparse

_GATILHOS = (
    "camera ip", "camera ao vivo", "abre a camera", "abrir a camera",
    "ver a camera", "mostra a camera", "mostrar a camera",
    "imagem da camera", "video da camera", "camera de seguranca",
    "camera da casa", "vigilancia", "tailscale camera",
    "camera pelo tailscale", "camera no tailscale",
)

_TIPOS = ("auto", "snapshot", "mjpeg", "hls", "rtsp")


def _norm(texto):
    t = unicodedata.normalize("NFKD", str(texto or "").lower())
    return "".join(c for c in t if not unicodedata.combining(c))


def eh_camera(prompt):
    t = _norm(prompt)
    return any(g in t for g in _GATILHOS)


def normalizar_url(url):
    u = str(url or "").strip()
    if not u:
        return ""
    if "://" not in u:
        u = "http://" + u
    p = urlparse(u)
    if p.scheme not in ("http", "https", "rtsp", "rtsps") or not p.hostname:
        return ""
    return u


def detectar_tipo(url, tipo="auto"):
    t = str(tipo or "auto").strip().lower()
    if t in _TIPOS and t != "auto":
        return t
    u = normalizar_url(url)
    if not u:
        return ""
    p = urlparse(u)
    caminho = (p.path or "").lower()
    query = (p.query or "").lower()
    if p.scheme in ("rtsp", "rtsps"):
        return "rtsp"
    if caminho.endswith(".m3u8") or "hls" in caminho:
        return "hls"
    if any(k in caminho or k in query for k in
           ("mjpeg", "mjpg", "videostream", "video.cgi", "stream")):
        return "mjpeg"
    if any(k in caminho or k in query for k in
           ("snapshot", "snap", "jpg", "jpeg", "image", "picture")):
        return "snapshot"
    return "mjpeg"


def eh_tailscale(url):
    """True se host e IP CGNAT 100.64.0.0/10 (faixa do Tailscale)."""
    p = urlparse(normalizar_url(url))
    try:
        return ipaddress.ip_address(p.hostname or "") in ipaddress.ip_network("100.64.0.0/10")
    except ValueError:
        return (p.hostname or "").endswith(".ts.net")


def url_com_auth(url, usuario="", senha=""):
    """Injeta Basic auth so na URL entregue ao navegador do dono."""
    u = normalizar_url(url)
    if not u or not usuario:
        return u
    p = urlparse(u)
    if p.username:
        return u
    auth = quote(str(usuario), safe="")
    if senha:
        auth += ":" + quote(str(senha), safe="")
    host = p.hostname or ""
    if ":" in host and not host.startswith("["):
        host = "[%s]" % host
    netloc = auth + "@" + host + ((":%d" % p.port) if p.port else "")
    return urlunparse((p.scheme, netloc, p.path, p.params, p.query, p.fragment))


def url_mascarada(url):
    """URL segura para texto/status: sem usuario/senha."""
    p = urlparse(normalizar_url(url))
    if not p.hostname:
        return ""
    host = p.hostname
    netloc = host + ((":%d" % p.port) if p.port else "")
    return urlunparse((p.scheme, netloc, p.path, "", "", ""))


def diagnostico(url, tipo="auto"):
    u = normalizar_url(url)
    if not u:
        return {"ok": False, "motivo": "sem_url"}
    p = urlparse(u)
    t = detectar_tipo(u, tipo)
    return {
        "ok": t != "rtsp",
        "tipo": t,
        "url": url_mascarada(u),
        "tailscale": eh_tailscale(u),
        "mixed_content": p.scheme == "http",
        "motivo": "rtsp_precisa_ponte" if t == "rtsp" else "pronto",
    }


def instrucoes_ponte():
    return (
        "RTSP não toca direto no navegador do iPhone. Ponte recomendada "
        "(go2rtc numa máquina da sua tailnet — PC, Raspberry ou servidor):\n"
        "```yaml\n"
        "# go2rtc.yaml (troque USUARIO/SENHA/IP pelos da SUA câmera)\n"
        "streams:\n"
        "  camera: rtsp://USUARIO:SENHA@IP-DA-CAMERA:554/caminho\n"
        "api:\n"
        "  listen: \":1984\"\n"
        "```\n"
        "Depois publique com HTTPS na tailnet: `tailscale serve --bg 1984` "
        "e cole no Zeus a URL "
        "`https://<maquina>.<sua-tailnet>.ts.net/api/stream.m3u8?src=camera` "
        "(HLS) ou `.../api/frame.jpeg?src=camera` (snapshot). "
        "Alternativa ffmpeg→HLS: `ffmpeg -rtsp_transport tcp -i "
        "rtsp://USUARIO:SENHA@IP:554/caminho -c:v copy -f hls "
        "-hls_time 1 -hls_list_size 3 camera.m3u8` servido por HTTPS."
    )


def _config(url=None, tipo=None, usuario=None, senha=None):
    return (
        normalizar_url(url if url is not None else os.getenv("CAMERA_IP_URL", "")),
        str(tipo if tipo is not None else os.getenv("CAMERA_IP_TIPO", "auto") or "auto"),
        str(usuario if usuario is not None else os.getenv("CAMERA_IP_USUARIO", "") or ""),
        str(senha if senha is not None else os.getenv("CAMERA_IP_SENHA", "") or ""),
    )


def responder(prompt, url=None, tipo=None, usuario=None, senha=None):
    """Linguagem natural, sem palavra magica. None = nao e camera."""
    if not eh_camera(prompt):
        return None
    u, t, _user, _pass = _config(url, tipo, usuario, senha)
    if not u:
        return (
            "🎥 Câmera IP ainda não configurada, Danilo. Dá pra ligar sim, "
            "e com o Tailscale no seu iPhone funciona de qualquer Wi-Fi: "
            "a câmera (ou um PC/go2rtc na rede dela) entra na sua tailnet "
            "e o Zeus mostra a imagem ao vivo. Configure nos Secrets "
            "`CAMERA_IP_URL` (snapshot/MJPEG/HLS), `CAMERA_IP_TIPO` "
            "(auto/snapshot/mjpeg/hls/rtsp) e, se a câmera pedir login, "
            "`CAMERA_IP_USUARIO`/`CAMERA_IP_SENHA` — nunca no código. "
            "Depois abre **🎥 Câmera IP ao vivo** na barra lateral. "
            "Detalhe: o app é HTTPS, então URL `http://100.x` é bloqueada "
            "pelo navegador; o caminho certo é publicar a ponte com "
            "`tailscale serve` e usar a URL `https://...ts.net/...`."
        )
    d = diagnostico(u, t)
    if d["tipo"] == "rtsp":
        return "🎥 Câmera RTSP configurada (%s).\n%s" % (d["url"], instrucoes_ponte())
    linhas = ["🎥 Câmera IP pronta: %s (%s%s)." % (
        d["url"], d["tipo"], ", via Tailscale" if d["tailscale"] else "")]
    if d["mixed_content"]:
        linhas.append(
            "⚠️ URL em http:// — o navegador pode bloquear dentro do app "
            "HTTPS (mixed content). Se não abrir, publique via "
            "`tailscale serve` e troque para a URL https://...ts.net.")
    linhas.append("Abre **🎥 Câmera IP ao vivo** na barra lateral pra ver "
                  "em tempo real.")
    return "\n".join(linhas)


def html_ao_vivo(url, tipo="auto", usuario="", senha="", refresh_s=1.0):
    """Player no navegador do celular: snapshot c/ refresh, MJPEG, HLS.

    Status honesto via eventos load/error do proprio navegador (e ele
    quem alcanca o 100.x pelo Tailscale). RTSP vira instrucao da ponte.
    """
    u = normalizar_url(url)
    if not u:
        return "<p>Configure a URL da câmera IP.</p>"
    t = detectar_tipo(u, tipo)
    if t == "rtsp":
        return ("<div style='font-family:sans-serif;color:#ddd'>"
                "<p>🎥 RTSP precisa da ponte go2rtc/ffmpeg (HLS/MJPEG) — "
                "veja as instruções no chat/sidebar.</p></div>")
    alvo = url_com_auth(u, usuario, senha)
    refresh_ms = max(200, int(float(refresh_s or 1.0) * 1000))
    base = """
<div style="font-family:sans-serif;color:#ddd;background:#0b1020;border-radius:12px;padding:10px">
 <div id="cam-status" style="font-size:14px;margin-bottom:6px">conectando à câmera…</div>
 %s
 <div style="font-size:12px;margin-top:6px;opacity:.8">%s</div>
</div>
<script>
(function(){
 var status=document.getElementById('cam-status');
 var url=%s;
 %s
})();
</script>"""
    rodape = html.escape("%s · %s" % (t, url_mascarada(u)))
    if t == "hls":
        midia = ('<video id="cam-video" autoplay muted playsinline controls '
                 'style="width:100%%;background:#000;border-radius:8px"></video>')
        script = """
 var v=document.getElementById('cam-video');
 v.addEventListener('playing',function(){status.textContent='🟢 ao vivo (HLS)';});
 v.addEventListener('error',function(){status.textContent='🔴 HLS não abriu — confira URL/Tailscale/HTTPS (mixed content bloqueia http).';});
 v.src=url; v.play().catch(function(){status.textContent='toque no play para iniciar o HLS';});
"""
    elif t == "snapshot":
        midia = ('<img id="cam-img" alt="câmera IP" '
                 'style="width:100%%;background:#000;border-radius:8px">')
        script = """
 var img=document.getElementById('cam-img'), ok=0;
 function tick(){
   var sep=url.indexOf('?')>=0?'&':'?';
   img.src=url+sep+'_ts='+Date.now();
 }
 img.onload=function(){ok++;status.textContent='🟢 ao vivo (snapshot, frame '+ok+')';};
 img.onerror=function(){status.textContent='🔴 snapshot não carregou — confira URL/login/Tailscale/HTTPS.';};
 tick(); setInterval(tick,%d);
""" % refresh_ms
    else:  # mjpeg
        midia = ('<img id="cam-img" alt="câmera IP" '
                 'style="width:100%%;background:#000;border-radius:8px">')
        script = """
 var img=document.getElementById('cam-img');
 img.onload=function(){status.textContent='🟢 ao vivo (MJPEG)';};
 img.onerror=function(){status.textContent='🔴 MJPEG não abriu — confira URL/login/Tailscale/HTTPS (mixed content bloqueia http).';};
 img.src=url;
"""
    return base % (midia, rodape, json.dumps(alvo), script)

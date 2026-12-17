"""Item 32 — RuView (ruvnet/RuView) nativo no Zeus.

Verdade fisica, sem fingir: o iPhone NAO le CSI. Quem le e o sensor
ESP32-S3 (firmware esp32-csi-node) na rede do ambiente; ele manda os
frames por UDP 5005 para o servidor RuView (sensing-server, Docker
ruvnet/wifi-densepose), que processa e serve:
  - UI web + REST em http://<servidor>:3000  (/health, /api/v1/...)
  - WebSocket ao vivo em ws://<servidor>:3001/ws/sensing
O celular so VISUALIZA: na mesma rede pelo IP local, ou de qualquer
Wi-Fi se o servidor estiver acessivel pela internet (tunel HTTPS/WSS
tipo Tailscale Funnel/Cloudflare Tunnel ou VPN). App em HTTPS nao
conecta em ws://http:// de LAN (mixed content) — precisa WSS/HTTPS.

Config (secrets/env, nunca no codigo, token nunca ecoado):
  RUVIEW_SERVER_URL  ex. http://192.168.0.50:3000 ou https://ruview.exemplo
  RUVIEW_WS_URL      opcional; sem ele deriva: https->wss mesma porta,
                     http com porta -> ws porta+1 (3000->3001)
  RUVIEW_API_TOKEN   opcional; REST Bearer, WS ?token=
"""
import json
import os
import re
import unicodedata
import urllib.request
from urllib.parse import quote, urlparse, urlunparse

_GATILHOS = (
    "ruview", "ru view", "densepose", "dense pose",
    "imagem do wifi", "imagens do wifi", "ver pelo wifi",
    "enxergar pelo wifi", "quem ta na sala", "quem esta na sala",
    "presenca pelo wifi", "sensor wifi", "csi do wifi",
)


def _norm(texto):
    t = unicodedata.normalize("NFKD", str(texto or "").lower())
    return "".join(c for c in t if not unicodedata.combining(c))


def eh_ruview(prompt):
    t = _norm(prompt)
    return any(g in t for g in _GATILHOS)


def normalizar_url(url):
    u = str(url or "").strip().rstrip("/")
    if not u:
        return ""
    if "://" not in u:
        u = "http://" + u
    p = urlparse(u)
    if p.scheme not in ("http", "https") or not p.hostname:
        return ""
    return urlunparse((p.scheme, p.netloc, p.path.rstrip("/"), "", "", ""))


def url_ws(server_url, ws_url="", token=""):
    """Deriva o WebSocket /ws/sensing do servidor RuView."""
    explicita = str(ws_url or "").strip()
    if explicita:
        base = explicita.rstrip("/")
        if "://" not in base:
            base = "ws://" + base
    else:
        srv = normalizar_url(server_url)
        if not srv:
            return ""
        p = urlparse(srv)
        if p.scheme == "https":
            esquema, porta = "wss", p.port
        else:
            esquema = "ws"
            porta = (p.port + 1) if p.port else None
        host = p.hostname
        netloc = host + ((":%d" % porta) if porta else "")
        base = urlunparse((esquema, netloc, p.path.rstrip("/"), "", "", ""))
    if not base.endswith("/ws/sensing"):
        base += "/ws/sensing"
    if token:
        base += "?token=" + quote(str(token), safe="")
    return base


def endpoints(server_url):
    srv = normalizar_url(server_url)
    if not srv:
        return {}
    return {
        "ui": srv + "/",
        "health": srv + "/health",
        "latest": srv + "/api/v1/sensing/latest",
        "vitals": srv + "/api/v1/vital-signs",
        "pose": srv + "/api/v1/pose/current",
    }


def _get_json(url, token="", timeout=4):
    req = urllib.request.Request(url, headers={"Accept": "application/json"})
    if token:
        req.add_header("Authorization", "Bearer " + str(token))
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.status, json.loads(r.read(200000).decode("utf-8", "replace"))


def status(server_url, token="", _get=_get_json):
    """Status real do servidor; nunca inventa presenca."""
    eps = endpoints(server_url)
    if not eps:
        return {"ok": False, "motivo": "sem_url"}
    try:
        codigo, health = _get(eps["health"], "")
    except Exception as e:
        return {"ok": False, "motivo": "inacessivel", "erro": type(e).__name__}
    saida = {"ok": codigo == 200, "health": health if isinstance(health, dict) else {}}
    try:
        _, latest = _get(eps["latest"], token)
        if isinstance(latest, dict):
            saida["latest"] = {k: latest.get(k) for k in
                               ("presence", "person_count", "motion",
                                "breathing_rate_bpm", "heartrate_bpm", "source")
                               if k in latest}
    except Exception as e:
        saida["latest_erro"] = type(e).__name__
    return saida


def _config(server_url=None, token=None):
    url = server_url if server_url is not None else os.getenv("RUVIEW_SERVER_URL", "")
    tok = token if token is not None else os.getenv("RUVIEW_API_TOKEN", "")
    return normalizar_url(url), str(tok or "")


def responder(prompt, server_url=None, token=None, _status=status):
    """Linguagem natural, sem palavra magica. None = nao e RuView."""
    if not eh_ruview(prompt):
        return None
    url, tok = _config(server_url, token)
    if not url:
        return (
            "📡 RuView ainda não está ligado aqui, Danilo — e vou ser direto: "
            "o iPhone não lê CSI. Quem lê é um sensor ESP32-S3 na rede do "
            "ambiente, mandando os frames pro servidor RuView "
            "(Docker `ruvnet/wifi-densepose`, UDP 5005 → UI/REST na porta "
            "3000, WebSocket ao vivo na 3001). Com o servidor no ar, "
            "configure `RUVIEW_SERVER_URL` (e `RUVIEW_API_TOKEN` se tiver) "
            "nos Secrets e abra **📡 RuView ao vivo** na barra lateral do "
            "app: o celular visualiza de qualquer Wi-Fi se o servidor "
            "estiver acessível por túnel HTTPS/WSS ou VPN; na mesma rede, "
            "pelo IP local."
        )
    st = _status(url, tok)
    if not st.get("ok"):
        return ("📡 Servidor RuView configurado (%s), mas não respondeu no "
                "/health agora (%s). Confira se o sensing-server está no ar "
                "e acessível deste aparelho/rede — sem resposta eu não "
                "invento imagem nem presença." % (url, st.get("motivo", "?")))
    linhas = ["📡 RuView ao vivo: servidor respondendo em %s" % url]
    latest = st.get("latest") or {}
    if latest:
        linhas.append("Último frame: " + ", ".join(
            "%s=%s" % (k, v) for k, v in latest.items()))
    linhas.append("Abre **📡 RuView ao vivo** na barra lateral pra ver a "
                  "imagem/pose em tempo real no celular.")
    return "\n".join(linhas)


def html_ao_vivo(server_url, ws_url="", token=""):
    """Canvas que conecta do NAVEGADOR do celular no WS do RuView.

    Desenha pose (keypoints) quando o frame traz, senao barras de
    amplitude CSI + presenca/sinais vitais. Sem frame = status honesto.
    """
    ws = url_ws(server_url, ws_url, token)
    if not ws:
        return "<p>Configure a URL do servidor RuView.</p>"
    return """
<div style="font-family:sans-serif;color:#ddd;background:#0b1020;border-radius:12px;padding:10px">
 <div id="rv-status" style="font-size:14px;margin-bottom:6px">conectando…</div>
 <canvas id="rv-canvas" width="640" height="420" style="width:100%%;background:#05070f;border-radius:8px"></canvas>
 <div id="rv-info" style="font-size:13px;margin-top:6px"></div>
</div>
<script>
(function(){
 var status=document.getElementById('rv-status'), info=document.getElementById('rv-info');
 var cv=document.getElementById('rv-canvas'), ctx=cv.getContext('2d');
 var wsUrl=%s;
 function achar(o,chaves,prof){
   if(!o||typeof o!=='object'||prof>5) return null;
   for(var i=0;i<chaves.length;i++){ if(o[chaves[i]]!==undefined) return o[chaves[i]]; }
   for(var k in o){ var v=achar(o[k],chaves,prof+1); if(v!==null&&v!==undefined) return v; }
   return null;
 }
 function desenhar(d){
   ctx.clearRect(0,0,cv.width,cv.height);
   var kp=achar(d,['keypoints','pose_keypoints','joints'],0);
   if(Array.isArray(kp)&&kp.length&&typeof kp[0]==='object'){
     ctx.fillStyle='#37e0a0'; ctx.strokeStyle='#37e0a0'; ctx.lineWidth=2;
     var pts=kp.map(function(p){return [ (p.x>1?p.x:p.x*cv.width), (p.y>1?p.y:p.y*cv.height) ];});
     ctx.beginPath(); pts.forEach(function(p,i){ i?ctx.lineTo(p[0],p[1]):ctx.moveTo(p[0],p[1]); }); ctx.stroke();
     pts.forEach(function(p){ ctx.beginPath(); ctx.arc(p[0],p[1],4,0,7); ctx.fill(); });
     return 'pose';
   }
   var amp=achar(d,['amplitude','amplitudes','csi_amplitude','features'],0);
   if(Array.isArray(amp)&&amp.length&&typeof amp[0]==='number'){
     var max=Math.max.apply(null,amp.map(Math.abs))||1, w=cv.width/amp.length;
     ctx.fillStyle='#4da3ff';
     amp.forEach(function(v,i){ var h=Math.abs(v)/max*(cv.height-20); ctx.fillRect(i*w,cv.height-h,Math.max(1,w-1),h); });
     return 'amplitude CSI';
   }
   ctx.fillStyle='#889'; ctx.font='16px sans-serif';
   ctx.fillText('frame recebido sem pose/amplitude',20,40);
   return 'frame';
 }
 var tentativas=0;
 function conectar(){
   var ws;
   try{ ws=new WebSocket(wsUrl); }catch(e){ status.textContent='erro ao abrir WebSocket: '+e; return; }
   ws.onopen=function(){ tentativas=0; status.textContent='🟢 ao vivo — recebendo do servidor RuView'; };
   ws.onmessage=function(ev){
     var d; try{ d=JSON.parse(ev.data); }catch(e){ return; }
     var tipo=desenhar(d);
     var pres=achar(d,['presence','present'],0), n=achar(d,['person_count','people','count'],0);
     var br=achar(d,['breathing_rate_bpm','breathing_rate','respiration'],0);
     var hr=achar(d,['heartrate_bpm','heart_rate_bpm','heart_rate'],0);
     var partes=['imagem: '+tipo];
     if(pres!==null) partes.push('presença: '+pres);
     if(n!==null) partes.push('pessoas: '+n);
     if(br!==null) partes.push('respiração: '+br+'/min');
     if(hr!==null) partes.push('coração: '+hr+'/min');
     info.textContent=partes.join(' · ');
   };
   ws.onclose=function(){
     tentativas++;
     status.textContent='🔴 desconectado — servidor acessível deste Wi-Fi? '+
       '(app HTTPS exige túnel WSS; LAN exige mesma rede) reconectando…';
     if(tentativas<20) setTimeout(conectar,3000);
   };
   ws.onerror=function(){ try{ws.close();}catch(e){} };
 }
 conectar();
})();
</script>
""" % json.dumps(ws)

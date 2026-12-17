"""Item 32 — visao combinada: camera do iPhone + RuView na mesma tela.

Como funciona no Zeus (honesto, sem fingir):
  - FUNDO: camera do proprio celular (getUserMedia), ao vivo e local.
    Nada do video sai do aparelho sem acao explicita do dono.
  - POR CIMA (overlay): pose/presenca do RuView, SO quando o sensor
    ESP32-S3 + servidor RuView estiverem conectados (WebSocket
    /ws/sensing). Sem sensor, a tela mostra a camera e o aviso
    "RuView aguardando sensor" — nenhum dado e inventado.
  - PAINEL AO LADO: status da camera, status do RuView, presenca,
    pessoas, respiracao e coracao quando o frame real trouxer.

Abrir a camera NAO liga o RuView: sao fontes diferentes. A camera
mostra o que esta na frente dela; o RuView le o Wi-Fi pelo sensor.
Juntar os dois e so a apresentacao na mesma tela.
"""
import html
import json
import os
import unicodedata

try:
    from agentes import zeus_camera_celular as _cel
    from agentes import zeus_ruview as _rv
except Exception:  # import direto (testes fora do pacote)
    import zeus_camera_celular as _cel
    import zeus_ruview as _rv

_GATILHOS = (
    "visao combinada", "camera com ruview", "camera e ruview",
    "camera + ruview", "camera mais ruview", "junta a camera",
    "juntar a camera", "junta os dois", "ruview na camera",
    "ruview por cima", "overlay do ruview", "overlay ruview",
    "camera com overlay", "duas telas", "mesma tela",
)


def _norm(texto):
    t = unicodedata.normalize("NFKD", str(texto or "").lower())
    return "".join(c for c in t if not unicodedata.combining(c))


def eh_visao_combinada(prompt):
    t = _norm(prompt)
    if any(g in t for g in _GATILHOS):
        return True
    # "abre a camera do celular com o ruview" e variantes livres:
    return ("camera" in t and "ruview" in t) or ("iphone" in t and "ruview" in t)


def _config(server_url=None, token=None):
    url = server_url if server_url is not None else os.getenv("RUVIEW_SERVER_URL", "")
    tok = token if token is not None else os.getenv("RUVIEW_API_TOKEN", "")
    return _rv.normalizar_url(url), str(tok or "")


def responder(prompt, server_url=None, token=None):
    """Linguagem natural, sem palavra magica. None = outro assunto."""
    if not eh_visao_combinada(prompt):
        return None
    url, _tok = _config(server_url, token)
    estado = (
        "O servidor RuView está configurado (%s): ao abrir, o overlay "
        "conecta e desenha pose/presença/vitais por cima da câmera."
        % url if url else
        "Sem sensor/servidor RuView configurado, a tela abre só com a "
        "câmera e o aviso **RuView aguardando sensor** — sem inventar "
        "pose nem presença. Quando o ESP32-S3 + servidor estiverem no "
        "ar, configure `RUVIEW_SERVER_URL` nos Secrets e o overlay "
        "passa a desenhar por cima automaticamente."
    )
    return (
        "📱📡 Visão combinada pronta, Danilo: abre **📱📡 Câmera + "
        "RuView (item 32)** na barra lateral. Você vai ver **uma tela "
        "só**: a câmera do iPhone ao vivo de fundo, o RuView desenhado "
        "por cima (pose/presença) e um painel ao lado com status, "
        "pessoas, respiração e coração.\n"
        "Direto ao ponto: abrir a câmera **não liga** o RuView — são "
        "fontes diferentes na mesma tela. " + estado + "\n"
        "O vídeo da câmera fica local no aparelho; nada é enviado sem "
        "você tocar em tirar/baixar a foto."
    )


def html_ao_vivo(server_url="", ws_url="", token="", lado="traseira",
                 ip_tailscale=""):
    """Camera de fundo + overlay RuView + painel. Sem sensor = honesto."""
    ws = _rv.url_ws(server_url, ws_url, token)
    facing = _cel.lado_camera(lado)
    ip = _cel.validar_ip_tailscale(ip_tailscale)
    etiqueta = ("Tailscale: %s · identificação apenas" % ip) if ip else \
        "Vídeo local · nada é enviado sem sua ação"
    ruview_inicial = (
        "📡 RuView: conectando ao servidor…" if ws else
        "📡 RuView aguardando sensor — câmera funcionando sozinha. "
        "Nenhuma pose/presença é inventada sem o ESP32-S3 + servidor.")
    tpl = """
<div style="font-family:sans-serif;color:#eef2ff;background:#0b1020;
 border-radius:14px;padding:12px;box-sizing:border-box">
 <div style="display:flex;flex-wrap:wrap;gap:10px">
  <div style="flex:2 1 280px;min-width:260px">
   <div id="vc-palco" style="position:relative;width:100%;aspect-ratio:3/4;
    background:#000;border-radius:10px;overflow:hidden">
    <video id="vc-video" autoplay muted playsinline
     style="position:absolute;inset:0;width:100%;height:100%;
     object-fit:cover;display:block"></video>
    <canvas id="vc-overlay" width="640" height="853"
     style="position:absolute;inset:0;width:100%;height:100%;
     pointer-events:none"></canvas>
    <div id="vc-badge" style="position:absolute;left:8px;top:8px;
     background:rgba(5,8,20,.72);border-radius:8px;padding:4px 8px;
     font-size:13px">📷 câmera desligada</div>
   </div>
   <canvas id="vc-canvas" style="display:none"></canvas>
   <img id="vc-foto" alt="Foto tirada no Zeus"
    style="display:none;width:100%;border-radius:10px;margin-top:8px">
   <div style="display:flex;flex-wrap:wrap;gap:8px;margin-top:10px">
    <button id="vc-ligar" type="button">▶️ Ligar câmera</button>
    <button id="vc-trocar" type="button">🔄 Frontal/traseira</button>
    <button id="vc-foto-btn" type="button">📸 Tirar foto</button>
    <button id="vc-parar" type="button">⏹️ Desligar</button>
    <a id="vc-baixar" download="zeus-foto.jpg"
     style="display:none;color:#ffd84d;font-weight:700;padding:8px 4px">
     ⬇️ Baixar foto</a>
   </div>
   <label style="display:block;font-size:13px;margin-top:8px">
    <input id="vc-mostrar" type="checkbox" checked> Mostrar overlay RuView
   </label>
   <label style="display:block;font-size:13px;margin-top:4px">
    Opacidade do overlay
    <input id="vc-opacidade" type="range" min="0" max="100" value="90">
   </label>
  </div>
  <div style="flex:1 1 180px;min-width:170px;background:#111936;
   border-radius:10px;padding:10px;box-sizing:border-box">
   <div style="font-weight:700;margin-bottom:8px">📱📡 Câmera + RuView</div>
   <div id="vc-cam-status" style="font-size:14px;margin-bottom:8px">
    📷 Toque em ligar e permita a câmera.</div>
   <div id="vc-rv-status" style="font-size:14px;margin-bottom:8px">__RV_INICIAL__</div>
   <div id="vc-vitais" style="font-size:14px;line-height:1.7">
    Presença: —<br>Pessoas: —<br>Respiração: —<br>Coração: —</div>
   <div style="font-size:12px;margin-top:10px;opacity:.82">__ETIQUETA__</div>
   <div style="font-size:12px;margin-top:6px;opacity:.82">
    Câmera e RuView são fontes diferentes na mesma tela: abrir a
    câmera não liga o sensor Wi-Fi.</div>
  </div>
 </div>
</div>
<script>
(function(){
 var camStatus=document.getElementById('vc-cam-status');
 var rvStatus=document.getElementById('vc-rv-status');
 var vitais=document.getElementById('vc-vitais');
 var badge=document.getElementById('vc-badge');
 var video=document.getElementById('vc-video');
 var overlay=document.getElementById('vc-overlay');
 var octx=overlay.getContext('2d');
 var canvas=document.getElementById('vc-canvas');
 var foto=document.getElementById('vc-foto');
 var baixar=document.getElementById('vc-baixar');
 var mostrar=document.getElementById('vc-mostrar');
 var opacidade=document.getElementById('vc-opacidade');
 var stream=null, facing=__FACING__, fotoUrl=null, ultimoFrame=null;
 var wsUrl=__WS_URL__;

 function nomeLado(){return facing==='user'?'frontal':'traseira';}
 function espelhar(){video.style.transform=facing==='user'?'scaleX(-1)':'';}
 function parar(silencioso){
   if(stream){stream.getTracks().forEach(function(t){t.stop();});}
   stream=null; video.srcObject=null;
   badge.textContent='📷 câmera desligada';
   if(!silencioso) camStatus.textContent='⏹️ Câmera desligada.';
 }
 function erro(e){
   var nome=(e&&e.name)||'';
   if(!window.isSecureContext){
     camStatus.textContent='🔴 A câmera exige HTTPS (ou localhost). Abra o Zeus pelo endereço seguro.';
   }else if(nome==='NotAllowedError'||nome==='SecurityError'){
     camStatus.textContent='🔴 Permissão negada. Permita a câmera para o Zeus/Safari e tente de novo.';
   }else if(nome==='NotFoundError'||nome==='OverconstrainedError'){
     camStatus.textContent='🔴 Câmera '+nomeLado()+' não encontrada neste aparelho.';
   }else if(nome==='NotReadableError'){
     camStatus.textContent='🔴 Câmera ocupada por outro app. Feche o outro app e tente de novo.';
   }else{
     camStatus.textContent='🔴 Não consegui abrir a câmera ('+(nome||'erro')+').';
   }
 }
 async function ligar(){
   if(!window.isSecureContext){erro({name:'SecurityError'});return;}
   if(!navigator.mediaDevices||!navigator.mediaDevices.getUserMedia){
     camStatus.textContent='🔴 Este navegador não oferece getUserMedia/câmera.';
     return;
   }
   parar(true);
   camStatus.textContent='📷 pedindo permissão da câmera '+nomeLado()+'…';
   try{
     stream=await navigator.mediaDevices.getUserMedia({
       audio:false,
       video:{facingMode:{ideal:facing},
              width:{ideal:1280},height:{ideal:720}}
     });
     video.srcObject=stream; espelhar();
     await video.play();
     camStatus.textContent='🟢 Câmera '+nomeLado()+' ao vivo (local, sem enviar vídeo).';
     badge.textContent='📷 ao vivo · '+nomeLado();
   }catch(e){erro(e);}
 }
 document.getElementById('vc-ligar').addEventListener('click',ligar);
 document.getElementById('vc-trocar').addEventListener('click',function(){
   facing=(facing==='user'?'environment':'user');
   if(stream) ligar();
   else camStatus.textContent='Câmera '+nomeLado()+' selecionada. Toque em ligar.';
 });
 document.getElementById('vc-parar').addEventListener('click',function(){parar(false);});
 document.getElementById('vc-foto-btn').addEventListener('click',function(){
   if(!stream||!video.videoWidth){
     camStatus.textContent='Ligue a câmera antes de tirar a foto.';return;
   }
   canvas.width=video.videoWidth; canvas.height=video.videoHeight;
   var ctx=canvas.getContext('2d');
   if(facing==='user'){ctx.translate(canvas.width,0);ctx.scale(-1,1);}
   ctx.drawImage(video,0,0,canvas.width,canvas.height);
   canvas.toBlob(function(blob){
     if(!blob){camStatus.textContent='🔴 Não consegui gerar a foto.';return;}
     if(fotoUrl) URL.revokeObjectURL(fotoUrl);
     fotoUrl=URL.createObjectURL(blob);
     foto.src=fotoUrl; foto.style.display='block';
     baixar.href=fotoUrl; baixar.style.display='inline-block';
     camStatus.textContent='📸 Foto pronta no aparelho. Baixe só se quiser guardar.';
   },'image/jpeg',0.92);
 });
 window.addEventListener('pagehide',function(){parar(true);});

 function achar(o,chaves,prof){
   if(!o||typeof o!=='object'||prof>5) return null;
   for(var i=0;i<chaves.length;i++){ if(o[chaves[i]]!==undefined) return o[chaves[i]]; }
   for(var k in o){ var v=achar(o[k],chaves,prof+1); if(v!==null&&v!==undefined) return v; }
   return null;
 }
 function desenhar(d){
   octx.clearRect(0,0,overlay.width,overlay.height);
   if(!d||!mostrar.checked) return;
   octx.globalAlpha=Number(opacidade.value)/100;
   var kp=achar(d,['keypoints','pose_keypoints','joints'],0);
   if(Array.isArray(kp)&&kp.length&&typeof kp[0]==='object'){
     octx.fillStyle='#37e0a0'; octx.strokeStyle='#37e0a0'; octx.lineWidth=4;
     var pts=kp.map(function(p){
       return [(p.x>1?p.x:p.x*overlay.width),
               (p.y>1?p.y:p.y*overlay.height)];});
     octx.beginPath();
     pts.forEach(function(p,i){ i?octx.lineTo(p[0],p[1]):octx.moveTo(p[0],p[1]); });
     octx.stroke();
     pts.forEach(function(p){
       octx.beginPath(); octx.arc(p[0],p[1],7,0,7); octx.fill(); });
   }
   var amp=achar(d,['amplitude','amplitudes','csi_amplitude','features'],0);
   if(Array.isArray(amp)&&amp.length&&typeof amp[0]==='number'){
     var max=Math.max.apply(null,amp.map(Math.abs))||1;
     var w=overlay.width/amp.length, base=overlay.height;
     octx.fillStyle='rgba(77,163,255,.75)';
     amp.forEach(function(v,i){
       var h=Math.abs(v)/max*(overlay.height*0.28);
       octx.fillRect(i*w,base-h,Math.max(1,w-1),h); });
   }
   octx.globalAlpha=1;
 }
 function painel(d){
   function v(chaves,sufixo){
     var x=achar(d,chaves,0);
     return (x===null||x===undefined)?'—':(x+(sufixo||''));
   }
   vitais.innerHTML='Presença: '+v(['presence','present'])+
     '<br>Pessoas: '+v(['person_count','people','count'])+
     '<br>Respiração: '+v(['breathing_rate_bpm','breathing_rate','respiration'],'/min')+
     '<br>Coração: '+v(['heartrate_bpm','heart_rate_bpm','heart_rate'],'/min');
 }
 mostrar.addEventListener('change',function(){desenhar(ultimoFrame);});
 opacidade.addEventListener('input',function(){desenhar(ultimoFrame);});

 if(!wsUrl){
   rvStatus.textContent='📡 RuView aguardando sensor — sem servidor '+
     'configurado, só a câmera aparece. Nada é inventado.';
 }else{
   var tentativas=0;
   function conectar(){
     var ws;
     try{ ws=new WebSocket(wsUrl); }
     catch(e){ rvStatus.textContent='📡 RuView: erro ao abrir WebSocket.'; return; }
     ws.onopen=function(){
       tentativas=0;
       rvStatus.textContent='🟢 RuView ao vivo — overlay sobre a câmera.';
     };
     ws.onmessage=function(ev){
       var d; try{ d=JSON.parse(ev.data); }catch(e){ return; }
       ultimoFrame=d; desenhar(d); painel(d);
     };
     ws.onclose=function(){
       tentativas++;
       rvStatus.textContent='🔴 RuView desconectado — sensor/servidor '+
         'acessível deste Wi-Fi? (app HTTPS exige túnel WSS) '+
         'reconectando… A câmera segue funcionando.';
       if(tentativas<20) setTimeout(conectar,3000);
     };
     ws.onerror=function(){ try{ws.close();}catch(e){} };
   }
   conectar();
 }
})();
</script>
"""
    return (tpl
            .replace("__RV_INICIAL__", html.escape(ruview_inicial))
            .replace("__ETIQUETA__", html.escape(etiqueta))
            .replace("__FACING__", json.dumps(facing))
            .replace("__WS_URL__", json.dumps(ws)))

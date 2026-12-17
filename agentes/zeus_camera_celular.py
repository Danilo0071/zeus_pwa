"""Item 32 — camera do proprio celular no Zeus.

O preview usa getUserMedia no navegador do aparelho. O video fica
local: nada e enviado ao Streamlit, ao GitHub ou a outro aparelho sem
uma acao explicita do dono (baixar/compartilhar a foto tirada).

O IP Tailscale e apenas uma etiqueta de identificacao opcional do
aparelho. Ele nao roteia nem publica o video; para outro aparelho ver
a camera seria necessario um servico de streaming/WebRTC separado.
"""
import html
import ipaddress
import json
import unicodedata

_GATILHOS = (
    "camera do celular", "camera do iphone", "camera do aparelho",
    "minha camera", "camera frontal", "camera traseira",
    "abre a selfie", "abrir a selfie", "modo selfie",
    "usar a camera do celular", "usa a camera do celular",
    "camera local", "preview da camera",
)

_LADOS = {
    "frontal": "user",
    "frente": "user",
    "selfie": "user",
    "user": "user",
    "traseira": "environment",
    "tras": "environment",
    "environment": "environment",
}


def _norm(texto):
    t = unicodedata.normalize("NFKD", str(texto or "").lower())
    return "".join(c for c in t if not unicodedata.combining(c))


def lado_camera(prompt_ou_lado="traseira"):
    """Normaliza frontal/traseira; padrao traseira."""
    t = _norm(prompt_ou_lado)
    for nome, facing in _LADOS.items():
        if nome in t:
            return facing
    return "environment"


def eh_camera_celular(prompt):
    t = _norm(prompt)
    return any(g in t for g in _GATILHOS)


def validar_ip_tailscale(ip):
    """Retorna o IP normalizado se for da faixa Tailscale, senao ''."""
    valor = str(ip or "").strip()
    if not valor:
        return ""
    try:
        endereco = ipaddress.ip_address(valor)
    except ValueError:
        return ""
    if endereco in ipaddress.ip_network("100.64.0.0/10"):
        return str(endereco)
    return ""


def responder(prompt, ip_tailscale=""):
    """Linguagem natural, sem palavra magica. None = outro assunto."""
    if not eh_camera_celular(prompt):
        return None
    lado = "frontal" if lado_camera(prompt) == "user" else "traseira"
    ip = validar_ip_tailscale(ip_tailscale)
    identificacao = (
        " Aparelho identificado pelo Tailscale: `%s`." % ip if ip else ""
    )
    return (
        "📱 Câmera do celular pronta, Danilo. Abre **📱 Câmera do "
        "celular** na barra lateral, escolhe frontal ou traseira "
        "(você pediu a %s) e toca em ligar. O iPhone vai pedir "
        "permissão da câmera — é só permitir.%s\n"
        "O vídeo fica **local no seu aparelho**: o Zeus não envia nem "
        "grava nada sem você tocar em tirar/baixar/compartilhar a foto. "
        "O IP do Tailscale serve só para identificar o celular; ele "
        "não publica a câmera para outro aparelho." % (lado, identificacao)
    )


def html_ao_vivo(ip_tailscale="", lado="traseira"):
    """Preview getUserMedia + foto local, frontal/traseira.

    Requer contexto seguro (HTTPS ou localhost) e permissao do dono.
    Nenhum frame sai do navegador por este HTML.
    """
    ip = validar_ip_tailscale(ip_tailscale)
    facing = lado_camera(lado)
    etiqueta = (
        "Tailscale: %s · identificação apenas" % ip
        if ip else "Vídeo local · nada é enviado sem sua ação"
    )
    return """
<div style="font-family:sans-serif;color:#eef2ff;background:#0b1020;
 border-radius:14px;padding:12px;box-sizing:border-box">
 <div id="cel-status" style="font-size:14px;margin-bottom:8px">
  Toque em ligar e permita a câmera.</div>
 <video id="cel-video" autoplay muted playsinline
  style="width:100%%;aspect-ratio:3/4;object-fit:cover;background:#000;
  border-radius:10px;display:block"></video>
 <canvas id="cel-canvas" style="display:none"></canvas>
 <img id="cel-foto" alt="Foto tirada no Zeus"
  style="display:none;width:100%%;border-radius:10px;margin-top:8px">
 <div style="display:flex;flex-wrap:wrap;gap:8px;margin-top:10px">
  <button id="cel-ligar" type="button">▶️ Ligar câmera</button>
  <button id="cel-trocar" type="button">🔄 Frontal/traseira</button>
  <button id="cel-foto-btn" type="button">📸 Tirar foto</button>
  <button id="cel-parar" type="button">⏹️ Desligar</button>
  <a id="cel-baixar" download="zeus-foto.jpg"
   style="display:none;color:#ffd84d;font-weight:700;padding:8px 4px">
   ⬇️ Baixar foto</a>
 </div>
 <div style="font-size:12px;margin-top:8px;opacity:.82">%s</div>
</div>
<script>
(function(){
 var status=document.getElementById('cel-status');
 var video=document.getElementById('cel-video');
 var canvas=document.getElementById('cel-canvas');
 var foto=document.getElementById('cel-foto');
 var baixar=document.getElementById('cel-baixar');
 var stream=null, facing=%s, fotoUrl=null;

 function nomeLado(){return facing==='user'?'frontal':'traseira';}
 function espelhar(){video.style.transform=facing==='user'?'scaleX(-1)':'';}
 function parar(silencioso){
   if(stream){stream.getTracks().forEach(function(t){t.stop();});}
   stream=null; video.srcObject=null;
   if(!silencioso) status.textContent='⏹️ Câmera desligada.';
 }
 function erro(e){
   var nome=(e&&e.name)||'';
   if(!window.isSecureContext){
     status.textContent='🔴 A câmera exige HTTPS (ou localhost). Abra o Zeus pelo endereço seguro.';
   }else if(nome==='NotAllowedError'||nome==='SecurityError'){
     status.textContent='🔴 Permissão negada. Permita a câmera para o Zeus/Safari e tente de novo.';
   }else if(nome==='NotFoundError'||nome==='OverconstrainedError'){
     status.textContent='🔴 Câmera '+nomeLado()+' não encontrada neste aparelho.';
   }else if(nome==='NotReadableError'){
     status.textContent='🔴 Câmera ocupada por outro app. Feche o outro app e tente de novo.';
   }else{
     status.textContent='🔴 Não consegui abrir a câmera ('+(nome||'erro')+').';
   }
 }
 async function ligar(){
   if(!window.isSecureContext){erro({name:'SecurityError'});return;}
   if(!navigator.mediaDevices||!navigator.mediaDevices.getUserMedia){
     status.textContent='🔴 Este navegador não oferece getUserMedia/câmera.';
     return;
   }
   parar(true);
   status.textContent='pedindo permissão da câmera '+nomeLado()+'…';
   try{
     stream=await navigator.mediaDevices.getUserMedia({
       audio:false,
       video:{facingMode:{ideal:facing},
              width:{ideal:1280},height:{ideal:720}}
     });
     video.srcObject=stream; espelhar();
     await video.play();
     status.textContent='🟢 Ao vivo — câmera '+nomeLado()+
       ' local, sem enviar vídeo.';
   }catch(e){erro(e);}
 }
 document.getElementById('cel-ligar').addEventListener('click',ligar);
 document.getElementById('cel-trocar').addEventListener('click',function(){
   facing=(facing==='user'?'environment':'user');
   if(stream) ligar();
   else status.textContent='Câmera '+nomeLado()+' selecionada. Toque em ligar.';
 });
 document.getElementById('cel-parar').addEventListener('click',function(){parar(false);});
 document.getElementById('cel-foto-btn').addEventListener('click',function(){
   if(!stream||!video.videoWidth){
     status.textContent='Ligue a câmera antes de tirar a foto.';return;
   }
   canvas.width=video.videoWidth; canvas.height=video.videoHeight;
   var ctx=canvas.getContext('2d');
   if(facing==='user'){
     ctx.translate(canvas.width,0); ctx.scale(-1,1);
   }
   ctx.drawImage(video,0,0,canvas.width,canvas.height);
   canvas.toBlob(function(blob){
     if(!blob){status.textContent='🔴 Não consegui gerar a foto.';return;}
     if(fotoUrl) URL.revokeObjectURL(fotoUrl);
     fotoUrl=URL.createObjectURL(blob);
     foto.src=fotoUrl; foto.style.display='block';
     baixar.href=fotoUrl; baixar.style.display='inline-block';
     status.textContent='📸 Foto pronta no aparelho. Baixe só se quiser guardar.';
   },'image/jpeg',0.92);
 });
 window.addEventListener('pagehide',function(){parar(true);});
})();
</script>""" % (html.escape(etiqueta), json.dumps(facing))

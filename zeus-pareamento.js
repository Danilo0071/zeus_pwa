/* Zeus app v5 (remoto, sem IPA): UMA voz Jarvis, igual a previa.
   Causa do bug: o botao telefoninho tinha DOIS donos — a previa
   (gravador sem transcricao no WKWebView) e a ponte nativa (wake
   word + TTS do iOS por cima). Resultado: monte de voz, sem nexo.
   v5: este script, carregado por ultimo, intercepta o toque em
   captura ANTES dos dois e vira o unico dono da escuta:
   grava -> servidor Zeus transcreve (/stt) -> respondTo da previa
   responde nos clipes Jarvis / TTS Antonio do servidor.
   Voz do aparelho: nunca. Nativo: nunca fala (so emergencia se o
   WKWebView negar microfone, e ai a fala dele e cortada na hora).
   Pareamento: aceita colar a mensagem inteira, extrai os 6
   digitos, erro fica na caixinha (antes fechava calado). */
(function(){
  if(window.__zeusV5)return; window.__zeusV5=true;
  /* Wi-Fi removido por Danilo (item 32 fora): some do menu e da folha
     de teste, sem tocar no resto da previa aprovada. */
  function esconderWifi(){
    try{
      var st=document.getElementById('zeusSemWifi');
      if(!st){st=document.createElement('style');st.id='zeusSemWifi';
        st.textContent='#wifiRow,#viewWifi,#wifiOpenBtn{display:none!important}';
        (document.head||document.documentElement).appendChild(st);}
      ['wifiRow','viewWifi'].forEach(function(id){
        var el=document.getElementById(id); if(el)el.remove();});
      document.querySelectorAll('button,.menu-row,.post,article').forEach(function(el){
        var t=(el.textContent||'');
        if(/wi-?fi/i.test(t)&&!/spotify|conector/i.test(t.replace(/wi-?fi e conectores/i,'')))
          el.style.display='none';
        else if(/wi-?fi e conectores/i.test(t))el.style.display='none';
      });
    }catch(e){}
  }
  window.__zeusEsconderWifi=esconderWifi;
  if(document.readyState==='loading')
    document.addEventListener('DOMContentLoaded',esconderWifi);
  esconderWifi();
  [300,1000,3000].forEach(function(ms){setTimeout(esconderWifi,ms);});
  try{var obsWifi=new MutationObserver(esconderWifi);
    obsWifi.observe(document.documentElement,{childList:true,subtree:true});
    setTimeout(function(){obsWifi.disconnect();},10000);}catch(e){}
  var URL_PADRAO='https://15mbxx2vv0.apps.bot-hosting.cloud';
  window.__zeusAppUrlPadrao=URL_PADRAO;
  function url(){return (localStorage.getItem('zeusAppUrl')||URL_PADRAO).replace(/\/$/,'');}
  function token(){return localStorage.getItem('zeusAppToken')||'';}
  function pareado(){return !!token();}
  window.__zeusPareado=pareado;
  function extrairCodigo(txt){
    var m=String(txt||'').match(/\d{6}/);
    return m?m[0]:String(txt||'').replace(/\D/g,'').slice(0,6);
  }
  window.__zeusExtrairCodigo=extrairCodigo;
  window.__zeusParearCodigo=function(u,codigo){
    return fetch((u||url()).replace(/\/$/,'')+'/parear',{method:'POST',
      headers:{'Content-Type':'application/json'},
      body:JSON.stringify({codigo:extrairCodigo(codigo)})})
      .then(function(r){return r.ok?r.json():null;})
      .then(function(d){
        if(!d||!d.token)return false;
        localStorage.setItem('zeusAppUrl',(u||url()).replace(/\/$/,''));
        localStorage.setItem('zeusAppToken',d.token);
        return true;
      }).catch(function(){return false;});
  };
  function bolha(quem,texto){
    var chat=document.getElementById('chat'); if(!chat||!texto)return;
    var d=document.createElement('div'); d.className='msg '+quem;
    d.textContent=texto; chat.appendChild(d); chat.scrollTop=chat.scrollHeight;
  }
  function status(t){var s=document.getElementById('statusText'); if(s)s.textContent=t;}
  function pedirPareamento(){
    if(document.getElementById('zeusParearCaixa'))return Promise.resolve(false);
    return new Promise(function(resolve){
      var fundo=document.createElement('div');
      fundo.id='zeusParearCaixa';
      fundo.style.cssText='position:fixed;inset:0;z-index:99999;background:rgba(0,0,0,.72);display:flex;align-items:center;justify-content:center;padding:24px;box-sizing:border-box';
      fundo.innerHTML='<div style="background:#1c1c1e;color:#fff;border-radius:20px;padding:22px;width:100%;max-width:340px;box-sizing:border-box;font-family:-apple-system,sans-serif">'
        +'<div style="font-size:19px;font-weight:700;margin-bottom:8px">Parear o Zeus</div>'
        +'<div style="font-size:15px;opacity:.85;margin-bottom:16px">Cola aqui o codigo de 6 digitos que o Zeus te mandou no Telegram (pode colar a mensagem inteira).</div>'
        +'<input id="zeusParearCodigo" inputmode="numeric" autocomplete="one-time-code" placeholder="000000" '
        +'style="width:100%;box-sizing:border-box;font-size:28px;letter-spacing:6px;text-align:center;padding:12px;border-radius:12px;border:1px solid #444;background:#000;color:#fff;margin-bottom:10px">'
        +'<div id="zeusParearErro" style="display:none;color:#ff9f0a;font-size:14px;margin-bottom:10px"></div>'
        +'<button id="zeusParearOk" style="width:100%;padding:14px;border:0;border-radius:999px;background:#fff;color:#000;font-size:17px;font-weight:700;margin-bottom:10px">Parear</button>'
        +'<button id="zeusParearCancelar" style="width:100%;padding:12px;border:0;border-radius:999px;background:transparent;color:#fff;font-size:16px">Cancelar</button>'
        +'</div>';
      document.body.appendChild(fundo);
      var entrada=fundo.querySelector('#zeusParearCodigo');
      var erro=fundo.querySelector('#zeusParearErro');
      setTimeout(function(){try{entrada.focus();}catch(e){}},50);
      function fechar(v){fundo.remove();resolve(v);}
      fundo.querySelector('#zeusParearCancelar').addEventListener('click',function(){fechar(false);});
      var tentando=false;
      function tentar(){
        if(tentando)return;
        var codigo=extrairCodigo(entrada.value);
        if(codigo.length!==6){erro.style.display='block';erro.textContent='Codigo incompleto: sao 6 digitos. Pede outro no Telegram: parear app.';return;}
        tentando=true; erro.style.display='none';
        window.__zeusParearCodigo(url(),codigo).then(function(ok){
          tentando=false;
          if(ok){bolha('zeus','Pareado, Danilo. Agora o telefoninho e o Spotify comandam de verdade aqui dentro.');fechar(true);}
          else{erro.style.display='block';erro.textContent='Codigo invalido ou vencido (vale 5 minutos). Pede outro no Telegram: parear app, e cola aqui.';entrada.select();}
        });
      }
      fundo.querySelector('#zeusParearOk').addEventListener('click',tentar);
      entrada.addEventListener('input',function(){if(extrairCodigo(entrada.value).length===6)tentar();});
      entrada.addEventListener('keydown',function(e){if(e.key==='Enter')tentar();});
    });
  }
  window.__zeusPedirPareamento=pedirPareamento;
  var filaTts=[], tocandoTts=false;
  function tocarTts(u){
    filaTts.push(u); if(tocandoTts)return; tocandoTts=true;
    (function proximo(){
      var atual=filaTts.shift();
      if(!atual){tocandoTts=false;return;}
      fetch(url()+'/tts',{method:'POST',
        headers:{'Content-Type':'application/json','X-Zeus-Token':token()},
        body:JSON.stringify({texto:atual.text})})
      .then(function(r){if(!r.ok)throw new Error(r.status);return r.blob();})
      .then(function(b){
        var a=document.getElementById('vozPlayer')||new Audio();
        a.src=URL.createObjectURL(b); a.volume=1; a.muted=false; a.playbackRate=0.98;
        a.onplaying=function(){if(atual.onstart)atual.onstart({});};
        a.onended=function(){if(atual.onend)atual.onend({});proximo();};
        a.onerror=function(){if(atual.onerror)atual.onerror({error:'tts'});proximo();};
        var p=a.play(); if(p&&p.catch)p.catch(function(){if(atual.onerror)atual.onerror({error:'play'});proximo();});
      })
      .catch(function(){if(atual.onerror)atual.onerror({error:'tts'});proximo();});
    })();
  }
  if('speechSynthesis' in window){
    var cancelOrig=window.speechSynthesis.cancel.bind(window.speechSynthesis);
    window.speechSynthesis.cancel=function(){
      filaTts=[];
      var a=document.getElementById('vozPlayer');
      if(a&&a.src&&a.src.indexOf('blob:')===0)try{a.pause();}catch(e){}
      try{cancelOrig();}catch(e){}
    };
    window.speechSynthesis.speak=function(u){
      if(pareado()){tocarTts(u);return;}
      setTimeout(function(){if(u.onerror)u.onerror({error:'sem-voz-jarvis'});},50);
    };
  }
  function calarTudo(){
    try{if(window.speechSynthesis)window.speechSynthesis.cancel();}catch(e){}
    var a=document.getElementById('vozPlayer');
    if(a)try{a.pause();}catch(e){}
  }
  function falando(){
    var a=document.getElementById('vozPlayer');
    if(a&&!a.paused&&!a.ended&&a.currentTime>0)return true;
    return tocandoTts;
  }
  var ultimoMe='', ultimoMeTs=0;
  function cortarNativo(){
    try{
      var h=window.webkit&&window.webkit.messageHandlers&&window.webkit.messageHandlers.zeus;
      if(h){h.postMessage({acao:'ouvir',texto:''});h.postMessage({acao:'ouvir',texto:''});}
    }catch(e){}
  }
  var nativoV5=function(quem,texto){
    texto=(texto||'').trim(); if(!texto)return;
    if(quem==='me'){
      cortarNativo();
      var agora=Date.now();
      if(texto===ultimoMe&&agora-ultimoMeTs<4000)return;
      ultimoMe=texto; ultimoMeTs=agora;
      rotear(texto);
      return;
    }
    cortarNativo();
  };
  try{
    Object.defineProperty(window,'zeusNativo',{
      configurable:true,
      get:function(){return nativoV5;},
      set:function(){}
    });
  }catch(e){window.zeusNativo=nativoV5;}
  window.__zeusNativoFix=nativoV5;
  function ehSpotify(t){
    return /spotify|curtida|playlist|toca\s|pausa|continua a m|pula|pr[oó]xima m|troca a m|volume.*(m[uú]sica|spotify)|(m[uú]sica|spotify).*volume/i.test(t);
  }
  function comandoServidor(texto){
    return fetch(url()+'/comando',{method:'POST',
      headers:{'Content-Type':'application/json','X-Zeus-Token':token()},
      body:JSON.stringify({texto:texto})})
      .then(function(r){return r.ok?r.json():null;}).catch(function(){return null;});
  }
  function falarJarvis(texto){
    if(!texto)return;
    if('speechSynthesis' in window&&window.SpeechSynthesisUtterance){
      window.speechSynthesis.speak(new SpeechSynthesisUtterance(texto));
    }
  }
  function rotear(texto){
    bolha('me',texto);
    if(pareado()&&ehSpotify(texto)){
      status('comandando o Spotify…');
      comandoServidor(texto).then(function(r){
        var resp=(r&&r.resposta)||'Spotify nao respondeu agora, Danilo.';
        bolha('zeus',resp); falarJarvis(resp); status('te esperando');
      });
      return;
    }
    if(window.__zeusTest&&window.__zeusTest.respondTo)
      window.__zeusTest.respondTo(texto);
  }
  window.__zeusRotearV5=rotear;
  var auto=false, gravando=false, rec=null, streamAtual=null;
  function marcarBotoes(){
    var p=document.getElementById('phoneBtn');
    if(p)p.setAttribute('aria-pressed',auto?'true':'false');
    var m=document.getElementById('micBtn');
    if(m)m.classList.toggle('on',gravando);
  }
  function esperarCalar(cb){
    var t0=Date.now();
    (function checa(){
      if(!auto&&!gravando)return;
      if(!falando()||Date.now()-t0>30000){setTimeout(cb,400);return;}
      setTimeout(checa,300);
    })();
  }
  function transcrever(blob){
    return fetch(url()+'/stt',{method:'POST',
      headers:{'Content-Type':blob.type||'audio/mp4','X-Zeus-Token':token()},
      body:blob})
      .then(function(r){return r.ok?r.json():null;})
      .then(function(d){return (d&&d.texto||'').trim();})
      .catch(function(){return '';});
  }
  function gravarUmaVez(){
    if(gravando)return;
    if(!(navigator.mediaDevices&&navigator.mediaDevices.getUserMedia&&window.MediaRecorder)){
      emergenciaNativa(); return;
    }
    gravando=true; marcarBotoes(); status('ouvindo você… pode falar');
    navigator.mediaDevices.getUserMedia({audio:{echoCancellation:true,noiseSuppression:true,autoGainControl:true}})
    .then(function(stream){
      streamAtual=stream;
      var mime='';
      ['audio/mp4','audio/webm;codecs=opus','audio/webm'].forEach(function(m){
        if(!mime&&window.MediaRecorder.isTypeSupported&&MediaRecorder.isTypeSupported(m))mime=m;
      });
      try{rec=mime?new MediaRecorder(stream,{mimeType:mime}):new MediaRecorder(stream);}
      catch(e){rec=new MediaRecorder(stream);}
      var chunks=[], t0=Date.now(), ouviu=false, silencioDesde=0, nivel=0, ctx=null;
      try{
        ctx=new (window.AudioContext||window.webkitAudioContext)();
        var src=ctx.createMediaStreamSource(stream);
        var an=ctx.createAnalyser(); an.fftSize=512; src.connect(an);
        var buf=new Uint8Array(an.frequencyBinCount);
        (function meter(){
          if(!gravando)return;
          an.getByteTimeDomainData(buf);
          var s=0; for(var i=0;i<buf.length;i++){var d=(buf[i]-128)/128;s+=d*d;}
          nivel=Math.sqrt(s/buf.length);
          requestAnimationFrame(meter);
        })();
      }catch(e){}
      rec.ondataavailable=function(ev){if(ev.data&&ev.data.size)chunks.push(ev.data);};
      rec.onstop=function(){
        stream.getTracks().forEach(function(t){t.stop();});
        if(ctx&&ctx.suspend)try{ctx.suspend();}catch(e){}
        var tipo=(rec&&rec.mimeType)||mime||'audio/mp4';
        gravando=false; rec=null; streamAtual=null; marcarBotoes();
        if(!ouviu||!chunks.length){
          if(auto){status('ouvindo você… pode falar');esperarCalar(gravarUmaVez);}
          else status('te esperando');
          return;
        }
        status('entendendo…');
        var blob=new Blob(chunks,{type:tipo});
        transcrever(blob).then(function(texto){
          if(texto)rotear(texto);
          else bolha('zeus','Nao consegui transcrever agora, Danilo. Fala de novo ou escreve aqui embaixo.');
          if(auto)esperarCalar(gravarUmaVez); else status('te esperando');
        });
      };
      rec.start(250);
      (function watch(){
        if(!gravando||!rec||rec.state==='inactive')return;
        if(nivel>0.045){ouviu=true;silencioDesde=0;}
        else if(ouviu&&!silencioDesde)silencioDesde=Date.now();
        if((ouviu&&silencioDesde&&Date.now()-silencioDesde>1500)||Date.now()-t0>25000||(!ouviu&&Date.now()-t0>10000)){
          try{rec.stop();}catch(e){}
          return;
        }
        setTimeout(watch,180);
      })();
    })
    .catch(function(){gravando=false;marcarBotoes();emergenciaNativa();});
  }
  function emergenciaNativa(){
    status('fala comecando com Zeus…');
    bolha('zeus','O microfone da pagina foi barrado aqui dentro, Danilo. Fala comecando com Zeus que eu ouco pelo app e respondo na minha voz.');
    try{
      var h=window.webkit&&window.webkit.messageHandlers&&window.webkit.messageHandlers.zeus;
      if(h)h.postMessage({acao:'ouvir',texto:''});
    }catch(e){}
  }
  function pararEscuta(){
    auto=false;
    if(rec&&rec.state!=='inactive')try{rec.stop();}catch(e){}
    gravando=false; marcarBotoes(); status('te esperando');
  }
  function tocarTelefone(){
    calarTudo();
    if(auto){pararEscuta();return;}
    if(!pareado()){pedirPareamento().then(function(ok){if(ok){auto=true;marcarBotoes();gravarUmaVez();}});return;}
    auto=true; marcarBotoes(); gravarUmaVez();
  }
  function tocarMic(){
    calarTudo();
    if(gravando){pararEscuta();return;}
    if(!pareado()){pedirPareamento().then(function(ok){if(ok)gravarUmaVez();});return;}
    auto=false; gravarUmaVez();
  }
  window.addEventListener('click',function(ev){
    var alvo=ev.target;
    if(!alvo||!alvo.closest)return;
    if(alvo.closest('#phoneBtn,#pipPhoneBtn')){
      ev.preventDefault();ev.stopPropagation();ev.stopImmediatePropagation();
      tocarTelefone(); return;
    }
    if(alvo.closest('#micBtn')){
      ev.preventDefault();ev.stopPropagation();ev.stopImmediatePropagation();
      tocarMic(); return;
    }
    if(alvo.closest('#spConnPlay,[data-spotify-play]')){
      ev.preventDefault();ev.stopPropagation();ev.stopImmediatePropagation();
      if(!pareado()){pedirPareamento();return;}
      status('comandando o Spotify…');
      comandoServidor('toca minhas curtidas no Spotify').then(function(r){
        var resp=(r&&r.resposta)||'Spotify nao respondeu agora, Danilo.';
        bolha('zeus',resp); falarJarvis(resp); status('te esperando');
      });
    }
  },true);
  window.__zeusV5Estado=function(){return {auto:auto,gravando:gravando,pareado:pareado()};};
})();

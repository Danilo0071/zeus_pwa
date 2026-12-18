/* Zeus app fix v6 (remoto, sem IPA): correcao minima pos-copia literal.
   So tres coisas: avatar centralizado, telefoninho/microfone donos da
   escuta (grava -> /stt do servidor -> respondTo da previa) e UMA voz
   Jarvis (/tts do servidor; voz do aparelho nunca).
   Sem Spotify, sem remover elemento da previa, sem MutationObserver:
   a v5 removia #viewWifi/#wifiRow e o openSheet da previa quebrava em
   null.classList, matando os botoes de menu/folha. Aqui cada modulo
   roda isolado em try/catch: se um falhar, o resto da previa vive. */
(function(){
  'use strict';
  if(window.__zeusFixV6)return; window.__zeusFixV6=true;
  function seguro(nome,fn){try{fn();}catch(e){try{console.warn('zeus-fix',nome,e);}catch(_){}}}

  /* 1) Avatar centralizado igual ao ajuste aprovado (168px, 58px do topo) */
  seguro('avatar',function(){
    var st=document.createElement('style'); st.id='zeusAvatarCentro';
    st.textContent=
      '.avatar-wrap{width:168px!important;height:168px!important;margin:40px auto 0!important}'+
      '.phone.expanded .avatar-wrap{width:262px!important;height:262px!important;margin-top:18px!important}'+
      '.avatar img{object-position:50% 50%!important}';
    (document.head||document.documentElement).appendChild(st);
  });

  var URL_PADRAO='https://15mbxx2vv0.apps.bot-hosting.cloud';
  function url(){try{return (localStorage.getItem('zeusAppUrl')||URL_PADRAO).replace(/\/$/,'');}catch(e){return URL_PADRAO;}}
  function token(){try{return localStorage.getItem('zeusAppToken')||'';}catch(e){return '';}}
  function pareado(){return !!token();}
  window.__zeusFixPareado=pareado;
  function extrairCodigo(txt){
    var m=String(txt||'').match(/\d{6}/);
    return m?m[0]:String(txt||'').replace(/\D/g,'').slice(0,6);
  }
  window.__zeusFixExtrairCodigo=extrairCodigo;
  function bolha(quem,texto){
    seguro('bolha',function(){
      var chat=document.getElementById('chat'); if(!chat||!texto)return;
      var d=document.createElement('div'); d.className='msg '+quem;
      d.textContent=texto; chat.appendChild(d); chat.scrollTop=chat.scrollHeight;
    });
  }
  function status(t){seguro('status',function(){
    var s=document.getElementById('statusText'); if(s)s.textContent=t;});}

  /* Pareamento: so pra voz (STT/TTS do servidor). Aceita colar a
     mensagem inteira do Telegram; erro fica visivel na caixinha. */
  function pedirPareamento(){
    if(document.getElementById('zeusParearCaixa'))return Promise.resolve(false);
    return new Promise(function(resolve){
      var fundo=document.createElement('div');
      fundo.id='zeusParearCaixa';
      fundo.style.cssText='position:fixed;inset:0;z-index:99999;background:rgba(0,0,0,.72);display:flex;align-items:center;justify-content:center;padding:24px;box-sizing:border-box';
      fundo.innerHTML='<div style="background:#1c1c1e;color:#fff;border-radius:20px;padding:22px;width:100%;max-width:340px;box-sizing:border-box;font-family:-apple-system,sans-serif">'
        +'<div style="font-size:19px;font-weight:700;margin-bottom:8px">Parear o Zeus</div>'
        +'<div style="font-size:15px;opacity:.85;margin-bottom:16px">Cola aqui o codigo de 6 digitos que o Zeus te mandou no Telegram (pode colar a mensagem inteira). E so pra minha voz funcionar aqui dentro.</div>'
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
      function fechar(v){try{fundo.remove();}catch(e){}resolve(v);}
      fundo.querySelector('#zeusParearCancelar').addEventListener('click',function(){fechar(false);});
      var tentando=false;
      function tentar(){
        if(tentando)return;
        var codigo=extrairCodigo(entrada.value);
        if(codigo.length!==6){erro.style.display='block';erro.textContent='Codigo incompleto: sao 6 digitos. Pede outro no Telegram: parear app.';return;}
        tentando=true; erro.style.display='none';
        fetch(url()+'/parear',{method:'POST',headers:{'Content-Type':'application/json'},
          body:JSON.stringify({codigo:codigo})})
          .then(function(r){return r.ok?r.json():null;})
          .then(function(d){
            tentando=false;
            if(d&&d.token){
              try{localStorage.setItem('zeusAppUrl',url());
                  localStorage.setItem('zeusAppToken',d.token);}catch(e){}
              bolha('zeus','Pareado, Danilo. Agora aperta o telefoninho e fala comigo.');
              fechar(true);
            }else{
              erro.style.display='block';
              erro.textContent='Codigo invalido ou vencido (vale 5 minutos). Pede outro no Telegram: parear app, e cola aqui.';
              try{entrada.select();}catch(e){}
            }
          })
          .catch(function(){tentando=false;erro.style.display='block';
            erro.textContent='Nao consegui falar com o servidor agora. Tenta de novo.';});
      }
      fundo.querySelector('#zeusParearOk').addEventListener('click',tentar);
      entrada.addEventListener('input',function(){if(extrairCodigo(entrada.value).length===6)tentar();});
      entrada.addEventListener('keydown',function(e){if(e.key==='Enter')tentar();});
    });
  }
  window.__zeusFixPedirPareamento=pedirPareamento;

  /* 2) Uma voz so: speechSynthesis da previa vira TTS Jarvis do
     servidor. Sem parear, silencio + texto na tela (nunca a voz
     feminina/desconhecida do aparelho). */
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
  seguro('voz-unica',function(){
    if(!('speechSynthesis' in window))return;
    var cancelOrig=window.speechSynthesis.cancel.bind(window.speechSynthesis);
    window.speechSynthesis.cancel=function(){
      filaTts=[];
      seguro('cancel',function(){
        var a=document.getElementById('vozPlayer');
        if(a&&a.src&&a.src.indexOf('blob:')===0)a.pause();
      });
      try{cancelOrig();}catch(e){}
    };
    window.speechSynthesis.speak=function(u){
      if(pareado()){tocarTts(u);return;}
      setTimeout(function(){try{if(u.onerror)u.onerror({error:'sem-voz-jarvis'});}catch(e){}},50);
    };
  });
  function calarTudo(){
    seguro('calar',function(){if(window.speechSynthesis)window.speechSynthesis.cancel();});
    seguro('calar-audio',function(){
      var a=document.getElementById('vozPlayer'); if(a)a.pause();});
  }
  function falando(){
    var a=document.getElementById('vozPlayer');
    if(a&&!a.paused&&!a.ended&&a.currentTime>0)return true;
    return tocandoTts;
  }

  /* Ponte nativa instalada: ela transcreve (wake word) e tenta falar
     por cima com a voz do iOS. Aqui a fala dele cai no respondTo da
     previa e a voz nativa e cortada (alternar 2x: para+inicia cala o
     sintetizador e preserva o estado de escuta). */
  function cortarNativo(){
    seguro('cortar-nativo',function(){
      var h=window.webkit&&window.webkit.messageHandlers&&window.webkit.messageHandlers.zeus;
      if(h){h.postMessage({acao:'ouvir',texto:''});h.postMessage({acao:'ouvir',texto:''});}
    });
  }
  var ultimoMe='', ultimoMeTs=0;
  function rotear(texto){
    bolha('me',texto);
    seguro('respondTo',function(){
      if(window.__zeusTest&&window.__zeusTest.respondTo)
        window.__zeusTest.respondTo(texto);
    });
  }
  window.__zeusFixRotear=rotear;
  seguro('ponte-nativa',function(){
    var nativo=function(quem,texto){
      texto=(texto||'').trim(); if(!texto)return;
      cortarNativo();
      if(quem!=='me')return; /* fala nativa: sem balao, sem voz */
      var agora=Date.now();
      if(texto===ultimoMe&&agora-ultimoMeTs<4000)return;
      ultimoMe=texto; ultimoMeTs=agora;
      rotear(texto);
    };
    try{
      Object.defineProperty(window,'zeusNativo',{
        configurable:true,get:function(){return nativo;},set:function(){}});
    }catch(e){window.zeusNativo=nativo;}
    window.__zeusFixNativo=nativo;
  });

  /* 3) Telefoninho/microfone: unico dono do toque (captura na janela,
     antes da previa e da ponte nativa). Grava -> /stt -> respondTo.
     So esses dois botoes sao interceptados; todo o resto e da previa. */
  var auto=false, gravando=false, rec=null;
  function marcarBotoes(){
    seguro('marcar',function(){
      var p=document.getElementById('phoneBtn');
      if(p)p.setAttribute('aria-pressed',auto?'true':'false');
      var m=document.getElementById('micBtn');
      if(m){m.classList.toggle('on',gravando);
            m.setAttribute('aria-pressed',gravando?'true':'false');}
      var ph=document.getElementById('phone');
      if(ph){ph.classList.toggle('auto',auto);
             ph.classList.toggle('listening',gravando);}
    });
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
  function emergenciaNativa(){
    status('fala comecando com Zeus…');
    bolha('zeus','O microfone da pagina foi barrado aqui dentro, Danilo. Fala comecando com Zeus que eu ouco pelo app e respondo na minha voz.');
    seguro('emergencia',function(){
      var h=window.webkit&&window.webkit.messageHandlers&&window.webkit.messageHandlers.zeus;
      if(h)h.postMessage({acao:'ouvir',texto:''});
    });
  }
  function gravarUmaVez(){
    if(gravando)return;
    if(!(navigator.mediaDevices&&navigator.mediaDevices.getUserMedia&&window.MediaRecorder)){
      emergenciaNativa(); return;
    }
    gravando=true; marcarBotoes(); status('ouvindo você… pode falar');
    navigator.mediaDevices.getUserMedia({audio:{echoCancellation:true,noiseSuppression:true,autoGainControl:true}})
    .then(function(stream){
      var mime='';
      ['audio/mp4','audio/webm;codecs=opus','audio/webm'].forEach(function(m){
        if(!mime&&window.MediaRecorder.isTypeSupported&&MediaRecorder.isTypeSupported(m))mime=m;
      });
      try{rec=mime?new MediaRecorder(stream,{mimeType:mime}):new MediaRecorder(stream);}
      catch(e){rec=new MediaRecorder(stream);}
      var chunks=[], t0=Date.now(), ouviu=false, silencioDesde=0, nivel=0, ctx=null;
      seguro('nivel',function(){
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
      });
      rec.ondataavailable=function(ev){if(ev.data&&ev.data.size)chunks.push(ev.data);};
      rec.onstop=function(){
        seguro('parar-stream',function(){stream.getTracks().forEach(function(t){t.stop();});});
        if(ctx&&ctx.suspend)try{ctx.suspend();}catch(e){}
        var tipo=(rec&&rec.mimeType)||mime||'audio/mp4';
        gravando=false; rec=null; marcarBotoes();
        if(!ouviu||!chunks.length){
          if(auto){status('ouvindo você… pode falar');esperarCalar(gravarUmaVez);}
          else status('te esperando');
          return;
        }
        status('entendendo…');
        transcrever(new Blob(chunks,{type:tipo})).then(function(texto){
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
  function pararEscuta(){
    auto=false;
    if(rec&&rec.state!=='inactive')try{rec.stop();}catch(e){}
    gravando=false; marcarBotoes(); status('te esperando');
  }
  function tocarTelefone(){
    calarTudo();
    if(auto){pararEscuta();return;}
    if(!pareado()){pedirPareamento().then(function(ok){
      if(ok){auto=true;marcarBotoes();gravarUmaVez();}});return;}
    auto=true; marcarBotoes(); gravarUmaVez();
  }
  function tocarMic(){
    calarTudo();
    if(gravando){pararEscuta();return;}
    if(!pareado()){pedirPareamento().then(function(ok){if(ok)gravarUmaVez();});return;}
    auto=false; gravarUmaVez();
  }
  seguro('toques',function(){
    window.addEventListener('click',function(ev){
      seguro('clique',function(){
        var alvo=ev.target;
        if(!alvo||!alvo.closest)return;
        if(alvo.closest('#phoneBtn,#pipPhoneBtn')){
          ev.preventDefault();ev.stopPropagation();ev.stopImmediatePropagation();
          tocarTelefone();
        }else if(alvo.closest('#micBtn')){
          ev.preventDefault();ev.stopPropagation();ev.stopImmediatePropagation();
          tocarMic();
        }
        /* qualquer outro botao: nao toca, e da previa */
      });
    },true);
  });
  window.__zeusFixEstado=function(){return {auto:auto,gravando:gravando,pareado:pareado()};};
})();

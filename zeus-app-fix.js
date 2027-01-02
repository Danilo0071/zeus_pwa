/* Zeus app fix v66 (remoto, sem IPA): voz UNICA Antonio pt-BR
   masculino do servidor, grave pela prosodia (Danilo 20/12 12:43:
   "So sobrou Antonio"). Voz do telefone FORA do caminho: nem
   principal nem reserva, feminina jamais. v66: player do WKWebView
   com handlers antes do src, guarda anti-evento-velho, retry interno
   blob->data URL e erro so apos falhar de verdade (print 12:50:
   erro-no-audio sem retry). Avatar/telefoninho iguais.
   Sem Spotify, sem remover elemento da previa, sem MutationObserver:
   a v5 removia #viewWifi/#wifiRow e o openSheet da previa quebrava em
   null.classList, matando os botoes de menu/folha. Aqui cada modulo
   roda isolado em try/catch: se um falhar, o resto da previa vive. */
(function(){
  'use strict';
  if(window.__zeusFixV29)return; window.__zeusFixV29=true;
  function seguro(nome,fn){try{fn();}catch(e){try{console.warn('zeus-fix',nome,e);}catch(_){}}}

  /* 1) Avatar centralizado igual ao ajuste aprovado (168px, 58px do topo) */
  seguro('avatar',function(){
    var st=document.createElement('style'); st.id='zeusAvatarCentro';
    st.textContent=
      '.avatar-wrap{width:168px!important;height:168px!important;margin:40px auto 0!important}'+
      '.phone.expanded .avatar-wrap{width:min(80vw,330px)!important;height:min(80vw,330px)!important;margin-top:18px!important}'+
      '.phone.expanded .top{min-height:392px!important}'+
      /* v73 capsula direita dona do toque: acima de avatar/status/chat,
         svg nao rouba o alvo, toque sem delay/zoom do WKWebView */
      '.capsule{z-index:70!important;pointer-events:auto!important}'+
      '.capsule button{pointer-events:auto!important;touch-action:manipulation!important;-webkit-tap-highlight-color:transparent}'+
      '.capsule button svg{pointer-events:none!important}'+
      '.capsule .mic-btn.on{color:#f6d67c!important;background:rgba(246,214,124,.18)!important}'+
      '.capsule button.mudo{color:#ff6b5e!important;background:rgba(255,107,94,.20)!important;position:relative}'+
      '.capsule button.mudo::after{content:"";position:absolute;left:18%;right:18%;top:50%;height:3px;background:#ff6b5e;transform:rotate(-38deg);border-radius:2px}'+
      '.phone.minimized{background:transparent!important}'+
      '.phone.minimized>*:not(.pip){visibility:hidden!important}'+
      '.phone.minimized .pip{display:block!important;z-index:80!important;background:transparent!important;pointer-events:none!important}'+
      '.phone.minimized .pip-card{pointer-events:auto!important;touch-action:none!important}'+
      '.avatar img{object-position:50% 50%!important}';
    (document.head||document.documentElement).appendChild(st);
  });


  /* v16: abrir o Zeus nao pode pausar o Spotify. Nenhum mic, TTS,
     play() ou AudioContext da previa antes do toque no
     telefoninho/mic; a previa destravava audio em qualquer toque
     (primeVoice/spEnsureAudio) e mudava a sessao pra playback. */
  var audioLiberado=false;
  function liberarAudio(){var ja=audioLiberado;audioLiberado=true;
    /* v50: fala que ficou pendente (audio barrado/sem parear) sai no
       primeiro gesto depois de pareado, sem Danilo repetir nada */
    if(!ja&&textoPendenteFala){var t=textoPendenteFala;guardarFalaPendente('');
      /* v62 ele ja tocou/falou: pendente sai agora, pareado ou nao */
      setTimeout(function(){falarJarvis(t);},60);}}
  /* v38 RAIZ mudo: liberarAudio so levantava a flag; o vozPlayer
     nunca tocou dentro de um gesto, entao o play() apos o fetch
     assincrono do /tts era rejeitado pelo iOS (autoplay) e a falha
     era engolida calada. Desbloqueia o ELEMENTO no toque do
     telefoninho/mic com silencio mudo de 0,05s. */
  var playerDesbloqueado=false, desbloqueandoPlayer=false;
  /* v39 RAIZ mudo (Danilo 19/12 12:49, transcricao perfeita, voz zero):
     1) tocarTts forcava audioSession 'play-and-record' no auto: a voz
        saia no fone de ouvido, quase inaudivel (a propria previa
        documenta isso e usa 'playback' falando). Agora TTS sempre
        'playback' (alto-falante, ignora chavinha silencioso) e volta
        pra 'play-and-record' so quando a fila acaba e segue ouvindo.
     2) desbloquearPlayer punha muted=true no elemento COMPARTILHADO e
        o limpar assincrono pausava/removia src sem conferir: se
        pousasse depois do blob do TTS, matava a fala calada. Agora
        silencio sem muted (wav vazio ja e mudo), limpar so se o src
        ainda for o data:, e so marca desbloqueado apos play() resolver
        (antes marcava antes e nunca retentava se o elemento faltasse).
     3) Qualquer falha (403 token morto no restart, rede, play()
        rejeitado, play() que nunca comeca) caia em silencio. Agora
        cai pra voz do aparelho pt-BR grave: nunca mudo. */
  function desbloquearPlayer(){
    if(playerDesbloqueado||desbloqueandoPlayer)return;
    /* v115: destrave trocava src e abortava o play() da fala em
       andamento (AbortError no print 21:25). Falando/baixando: nao mexe. */
    if(typeof tocandoTts!=='undefined'&&tocandoTts)return;
    seguro('desbloquear-player',function(){
      var a=document.getElementById('vozPlayer'); if(!a)return;
      desbloqueandoPlayer=true;
      var silencio='data:audio/wav;base64,UklGRiQAAABXQVZFZm10IBAAAAABAAEAQB8AAEAfAAABAAgAZGF0YQAAAAA=';
      try{a.setAttribute('playsinline','');}catch(e){}
      instalarDonoUnicoVozPlayer();
      comVozPlayerInterno(function(){a.src=silencio;});
      var limpar=function(){desbloqueandoPlayer=false;
        try{if(a.src===silencio||a.currentSrc===silencio){
          /* v66: sem load() apos remover o src: load() vazio dispara
             error no elemento e o onerror velho da fala anterior
             virava erro-no-audio fantasma na tela (print 12:50) */
          comVozPlayerInterno(function(){a.pause();a.onplaying=null;a.onended=null;a.onerror=null;a.removeAttribute('src');});}}catch(e){}};
      var pr=comVozPlayerInterno(function(){return a.play();});
      setTimeout(function(){if(desbloqueandoPlayer&&!playerDesbloqueado)limpar();},1500); /* v49 play() pendurado nao trava o destrave pra sempre */
      if(pr&&pr.then)pr.then(function(){playerDesbloqueado=true;telemetria('unlock_ok');limpar();})
        .catch(function(e){telemetria('unlock_falha',(e&&e.name)||'play');limpar();});
      else{playerDesbloqueado=true;limpar();}
      /* v52 RESTAURA caminho que funcionava (ate v48): destrava
         tambem a voz masculina do aparelho DENTRO do gesto. A v49
         tirou o prime-synth e o fallback passou a nascer barrado/
         mudo no WKWebView. Utterance muda, volume 0. */
      seguro('prime-synth',function(){
        if(window.__zeusFixSpeakOrig&&window.SpeechSynthesisUtterance){
          var u=new SpeechSynthesisUtterance(' '); u.volume=0; u.rate=10;
          try{u.lang='pt-BR';}catch(e){}
          window.__zeusFixSpeakOrig(u);}});
    });
  }
  window.__zeusFixDesbloquearPlayer=desbloquearPlayer;
  window.__zeusFixAudioLiberado=function(){return audioLiberado;};
  seguro('liberar-no-toque',function(){
    ['pointerdown','keydown','touchstart'].forEach(function(ev){
      window.addEventListener(ev,function(e){liberarAudio();try{if(e.target&&e.target.closest&&e.target.closest('#composer,#input,#phoneBtn,#micBtn,#pipPhoneBtn,#phone'))desbloquearPlayer();}catch(_){}},{capture:true,passive:true}); /* v48 gesto no composer destrava vozPlayer; Spotify intocado */});
  });
  seguro('gate-audio',function(){
    if(window.HTMLMediaElement&&HTMLMediaElement.prototype.play){
      var playOrig=HTMLMediaElement.prototype.play;
      HTMLMediaElement.prototype.play=function(){
        if(!audioLiberado||Date.now()<(window.__zeusSpotifySilencioAte||0))
          return Promise.reject(new Error('audio-barrado-ate-telefoninho'));
        return playOrig.apply(this,arguments);
      };
    }
    if(navigator.mediaDevices&&navigator.mediaDevices.getUserMedia){
      var gumOrig=navigator.mediaDevices.getUserMedia.bind(navigator.mediaDevices);
      navigator.mediaDevices.getUserMedia=function(c){
        if(!audioLiberado)return Promise.reject(new Error('mic-barrado-ate-telefoninho'));
        /* v30 escuta longe igual Muse: supressao de ruido + eco +
           ganho automatico em TODO pedido de microfone (previa e fix),
           sem cortar voz longe. WKWebView pode ignorar parte; o gate
           adaptativo do PCM cobre o resto. */
        try{
          if(c&&c.audio){
            var a=(typeof c.audio==='object')?c.audio:{};
            if(a.noiseSuppression===undefined)a.noiseSuppression=true;
            if(a.echoCancellation===undefined)a.echoCancellation=true;
            if(a.autoGainControl===undefined)a.autoGainControl=true;
            if(a.channelCount===undefined)a.channelCount=1;
            if(a.sampleRate===undefined)a.sampleRate={ideal:16000}; /* v62 Claudio: mono 16kHz ideal, sem forcar o iPhone */
            c=Object.assign({},c,{audio:a});
          }
        }catch(e){}
        return gumOrig(c);
      };
    }
    ['AudioContext','webkitAudioContext'].forEach(function(nome){
      var Orig=window[nome]; if(!Orig)return;
      function CtxGate(){
        if(audioLiberado)return new Orig();
        var no={connect:function(){return no;},disconnect:function(){},
          gain:{value:1},threshold:{value:0},ratio:{value:1},
          attack:{value:0},release:{value:0},fftSize:512,
          frequencyBinCount:256,getByteTimeDomainData:function(){}};
        return {state:'suspended',destination:no,
          createMediaStreamSource:function(){return no;},
          createMediaElementSource:function(){return no;},
          createAnalyser:function(){return no;},
          createGain:function(){return no;},
          createDynamicsCompressor:function(){return no;},
          resume:function(){return Promise.resolve();},
          suspend:function(){return Promise.resolve();},
          close:function(){return Promise.resolve();}};
      }
      CtxGate.prototype=Orig.prototype; window[nome]=CtxGate;
    });
    try{
      if(navigator.audioSession){
        var sessao=navigator.audioSession;
        Object.defineProperty(navigator,'audioSession',{configurable:true,
          get:function(){return new Proxy(sessao,{
            set:function(alvo,prop,valor){
              if(prop==='type'&&!audioLiberado)return true;
              alvo[prop]=valor;return true;},
            get:function(alvo,prop){return alvo[prop];}});}});
      }
    }catch(e){}
  });

  var URL_PADRAO='https://15mbxx2vv0.apps.bot-hosting.cloud';
  function url(){try{return (localStorage.getItem('zeusAppUrl')||URL_PADRAO).replace(/\/$/,'');}catch(e){return URL_PADRAO;}}

  function zeusNovoInteractionId(){return 'local-'+Math.random().toString(16).slice(2)+Date.now().toString(16);}
  var interactionIdAtual=null;
  function zeusInteractionId(){if(!interactionIdAtual)interactionIdAtual=zeusNovoInteractionId();return interactionIdAtual;}
  function zeusResetInteractionId(){interactionIdAtual=zeusNovoInteractionId();return interactionIdAtual;}
  var _tokenStreamlit='';
  function token(){if(_tokenStreamlit)return _tokenStreamlit;
    try{return localStorage.getItem('zeusAppToken')||'';}catch(e){return '';}}
  /* Token curto so-conversa cunhado pelo app.py (2h, escopo minimo):
     chega por postMessage do componente, fica so na memoria. Com ele a
     v35 chama /conversa DIRETO no servidor do bot, fora do processo
     Streamlit: commit da ponte/rerun nao mata a pergunta longa. */
  try{window.addEventListener('message',function(e){
    var d=e&&e.data;
    if(d&&d.tipo==='zeus:token'&&d.token)_tokenStreamlit=String(d.token);
  });}catch(e){}
  /* v153 handshake: token enviado antes do fix carregar se perdia e
     a conversa caia na ponte Streamlit/pre-via, nunca na rota direta
     (/prova vivo, 0/4). Cliente pede o token ao pai ate receber. */
  function pedirToken(){try{if(window.parent&&window.parent!==window)
    window.parent.postMessage({tipo:'zeus:pedir-token'},'*');}catch(e){}}
  window.__zeusFixPedirToken=pedirToken;
  /* Pagina direta fora do iframe (Danilo 30/12 20:55): dentro do
     Streamlit sao DOIS iframes aninhados e o Safari nao deixa o
     microfone atravessar (sem pedido de permissao, mic nao abre).
     O Streamlit abre esta mesma tela limpa como pagina principal
     (top-level) com o token curto no fragmento #t= (fragmento nao
     vai pro servidor); aqui ele entra na memoria e some da URL. */
  try{
    var _mHash=String(location.hash||'').match(/[#&]t=(st1\.[0-9]+\.[0-9a-f]+)/);
    if(_mHash){_tokenStreamlit=_mHash[1];
      if(history&&history.replaceState)
        history.replaceState(null,'',location.pathname+location.search);}
  }catch(e){}
  /* v35 no Streamlit (Danilo 30/12): ?streamlit=1 liga o roteador novo
     todo pelo Python do Streamlit (componente bidirecional), sem codigo
     de pareamento e sem chave na pagina. pareado() vira true so nesse
     modo: a conversa sai da resposta local e vai ao roteador. */
  function modoStreamlit(){try{return /[?&]streamlit=1/.test(location.search);}catch(e){return false;}}
  window.__zeusFixModoStreamlit=modoStreamlit;
  function pareado(){return modoStreamlit()||!!token();}
  window.__zeusFixPareado=pareado;
  /* v53 telemetria de voz: codigos apenas, nunca texto/fala. Vai pro
     log do servidor; diagnostico remoto sem pedir teste ao Danilo. */
  function telemetria(evento,detalhe){
    try{if(!pareado())return;
      fetch(url()+'/telemetria',{method:'POST',keepalive:true,
        headers:{'Content-Type':'application/json','X-Zeus-Token':token()},
        body:JSON.stringify({evento:String(evento||'').slice(0,40),
          detalhe:String(detalhe||'').slice(0,80),versao:153})}).catch(function(){});
    }catch(e){}
  }
  window.__zeusFixTelemetria=telemetria;

  /* v55 RAIZ clima mudo (Danilo 21:04, v54): DOIS donos do mesmo
     #vozPlayer. A previa, ao fechar o clima, chama speak(clips) e
     playClips poe assets/voz-clima-*.mp3 + onended/onerror no
     elemento; a vigia do fix chama o TTS Donato no MESMO elemento.
     O barrar-clipes de 200ms pausava/removia o asset e disparava
     'ended', a previa avancava pro proximo clipe e sobrescrevia o
     blob do TTS (e os handlers): a resposta ficava escrita e a voz
     morria na corrida. Correcao: dono unico. Clipe da previa nunca
     entra no elemento, play/pause/load/handlers externos nao roubam
     o TTS; so o fix (destrave + Donato + calarTudo) opera o player.
     Spotify nao usa este elemento e fica intocado. */
  var vozPlayerInterno=false;
  function comVozPlayerInterno(fn){var antes=vozPlayerInterno;vozPlayerInterno=true;
    try{return fn();}finally{vozPlayerInterno=antes;}}
  function instalarDonoUnicoVozPlayer(){
    var a=document.getElementById('vozPlayer'); if(!a)return a;
    var primeira=!a.__zeusDonoUnico;
    if(primeira){try{Object.defineProperty(a,'__zeusDonoUnico',{value:true});}catch(e){a.__zeusDonoUnico=true;}}
    var proto=(window.HTMLMediaElement&&HTMLMediaElement.prototype)||{};
    function guardarProp(nome,barrar){
      /* descriptor na cadeia inteira: src/muted sao do
         HTMLMediaElement, onended/onerror sao do HTMLElement;
         sem o setter real o browser nao chama o handler. */
      var desc=null,nivel=a;
      try{while(nivel&&!desc){desc=Object.getOwnPropertyDescriptor(nivel,nome);
        nivel=Object.getPrototypeOf(nivel);}}catch(e){}
      var valor=a[nome];
      try{Object.defineProperty(a,nome,{configurable:true,
        get:function(){return (desc&&desc.get)?desc.get.call(a):valor;},
        set:function(v){
          if(!vozPlayerInterno&&barrar&&barrar(v)){telemetria('vozplayer_externo_barrado',nome);return;}
          valor=v; if(desc&&desc.set)desc.set.call(a,v);}});}catch(e){}
    }
    if(primeira){
      guardarProp('src',function(v){return !!String(v||'');}); /* v56: qualquer src externo derruba o TTS (clipe data:/assets); so o fix poe src */
      guardarProp('muted',function(v){return !!v&&tocandoTts;});
      guardarProp('volume',function(v){return tocandoTts&&Number(v)<1;});
      guardarProp('playbackRate',function(){return tocandoTts;});
      ['onplaying','onended','onerror','onloadedmetadata'].forEach(function(nome){
        guardarProp(nome,function(){return true;});});
    }
    var playOrig=(a.play&&a.play!==a.__zeusPlayGuardado)?a.play.bind(a):null;
    if(playOrig)a.__zeusPlayGuardado=a.play=function(){
      if(!vozPlayerInterno){telemetria('vozplayer_externo_barrado','play');
        var e=new Error('vozplayer-dono-unico');e.name='ZeusClipBarrado'; /* v58 RAIZ v57: NotAllowedError fazia playClips cair em blocked() (pede toque, mudo); nome generico cai em onAllFail('error')->deviceSpeak->TTS Donato. AbortError tambem nao: pendura a cadeia. */
        return Promise.reject(e);}
      return playOrig();};
    var pauseOrig=(a.pause&&a.pause!==a.__zeusPauseGuardado)?a.pause.bind(a):null;
    if(pauseOrig)a.__zeusPauseGuardado=a.pause=function(){
      if(!vozPlayerInterno&&tocandoTts){telemetria('vozplayer_externo_barrado','pause');return;}
      return pauseOrig();};
    var loadOrig=(a.load&&a.load!==a.__zeusLoadGuardado)?a.load.bind(a):null;
    if(loadOrig)a.__zeusLoadGuardado=a.load=function(){
      if(!vozPlayerInterno&&tocandoTts){telemetria('vozplayer_externo_barrado','load');return;}
      return loadOrig();};
    var setAttrOrig=(a.setAttribute&&a.setAttribute!==a.__zeusSetAttrGuardado)?a.setAttribute.bind(a):null;
    if(setAttrOrig)a.__zeusSetAttrGuardado=a.setAttribute=function(nome,v){
      if(!vozPlayerInterno&&nome==='src'&&String(v||'')){ /* v56 idem setAttribute */
        telemetria('vozplayer_externo_barrado','setAttribute-src');return;}
      return setAttrOrig(nome,v);};
    var remAttrOrig=(a.removeAttribute&&a.removeAttribute!==a.__zeusRemAttrGuardado)?a.removeAttribute.bind(a):null;
    if(remAttrOrig)a.__zeusRemAttrGuardado=a.removeAttribute=function(nome){
      if(!vozPlayerInterno&&nome==='src'&&tocandoTts){
        telemetria('vozplayer_externo_barrado','removeAttribute-src');return;}
      return remAttrOrig(nome);};
    return a;
  }
  window.__zeusFixDonoUnicoVozPlayer=instalarDonoUnicoVozPlayer;
  seguro('dono-unico-vozplayer',function(){instalarDonoUnicoVozPlayer();});
  /* v50 RAIZ Slack/voz no aparelho: comando Slack sem parear ou com
     403 era DESCARTADO (so a fala ficava pendente) e o reload de
     atualizacao apagava o resto. Pendentes persistem no aparelho e
     executam sozinhos ao parear, sem Danilo repetir o pedido. */
  var textoPendenteFala='', comandoPendenteSlack='';
  try{textoPendenteFala=localStorage.getItem('zeusFalaPendente')||'';
      comandoPendenteSlack=localStorage.getItem('zeusSlackPendente')||'';}catch(e){}
  function guardarFalaPendente(t){textoPendenteFala=String(t||'');
    try{if(textoPendenteFala)localStorage.setItem('zeusFalaPendente',textoPendenteFala);
        else localStorage.removeItem('zeusFalaPendente');}catch(e){}}
  function guardarSlackPendente(t){comandoPendenteSlack=String(t||'');
    try{if(comandoPendenteSlack)localStorage.setItem('zeusSlackPendente',comandoPendenteSlack);
        else localStorage.removeItem('zeusSlackPendente');}catch(e){}}
  function aoParear(){
    if(comandoPendenteSlack){var c=comandoPendenteSlack;guardarSlackPendente('');
      if(/ligacao com o servidor caiu|Pareia comigo primeiro|Guardei seu pedido/.test(textoPendenteFala))guardarFalaPendente('');
      executarSlack(c);return;}
    if(textoPendenteFala){var t=textoPendenteFala;guardarFalaPendente('');
      setTimeout(function(){falarJarvis(t);},400);}
  }
  window.__zeusFixAoParear=aoParear;
  window.__zeusFixPendenteSlack=function(){return comandoPendenteSlack;};
  window.__zeusFixPendenteFala=function(){return textoPendenteFala;};
  function extrairCodigo(txt){
    var m=String(txt||'').match(/\d{6}/);
    return m?m[0]:String(txt||'').replace(/\D/g,'').slice(0,6);
  }
  window.__zeusFixExtrairCodigo=extrairCodigo;

  /* Danilo 30/12 tela limpa igual app v35: chat + valor + Spotify +
     telefone/mudo/tela secundaria. Sem tabbar, sem setinha/mais embaixo,
     sem quarto botao lateral, menu so com Spotify. Conversa no fluxo,
     painel de valor sempre visivel, nada sobreposto. */
  seguro('tela-limpa-v35',function(){
    var st=document.createElement('style');st.id='zeus-tela-limpa';
    st.textContent='.tabbar{display:none!important}'
      +'#micBtn{display:none!important}'
      /* conversa Danilo: foto anexar impossivel com + escondido.
         + visivel = anexar foto (44px), igual enviar. */
      +'.composer .plus{display:grid!important;place-items:center;width:44px;height:44px;min-width:44px;flex:0 0 auto;background:none;border:0;color:#fff;cursor:pointer}'
      /* Danilo 01/01 12:43: sem opcao de enviar, so falar. Botao enviar
         SEMPRE visivel no celular (44px), campo Mensagem ao lado. */
      +'.composer .send{display:grid!important;place-items:center;width:44px;height:44px;min-width:44px;border-radius:50%;background:#fff;color:#000;flex:0 0 auto;border:0;cursor:pointer}'
      +'.composer input{display:block!important;flex:1 1 auto;min-width:0;font-size:16px}'
      +'.composer{margin-bottom:calc(12px + env(safe-area-inset-bottom))}'
      +'.chat{flex:1 1 auto;min-height:0;overflow-y:auto}'
      +'.trade{flex:0 0 auto;position:relative;z-index:1}'
      +'.sheet .menu-row:not(#spotifyRow){display:none!important}'
      +'#viewConectores{display:none!important}'
      /* Danilo 30/12 20:47: a escrita dele aparece EMBAIXO, ao vivo,
         enquanto fala ou digita. Barra propria acima do composer,
         sempre visivel quando ha transcricao; bolha interim no chat
         tambem forcada visivel. */
      +'#zeusTranscricaoAoVivo{display:none;flex:0 0 auto;margin:6px 12px 0;'
      +'padding:9px 12px;border-radius:14px;background:rgba(255,214,10,.14);'
      +'border:1px solid rgba(255,214,10,.55);color:#fff;'
      +'font:500 15px/1.35 -apple-system,sans-serif;word-break:break-word}'
      +'#zeusTranscricaoAoVivo.show{display:block!important}'
      +'#zeusInterim{display:block!important;opacity:.92}';
    document.head.appendChild(st);
  });
  seguro('botao-enviar-visivel',function(){
    var input=document.getElementById('input');
    var send=document.querySelector('#composer .send');
    if(input){input.setAttribute('enterkeyhint','send');
      input.setAttribute('placeholder','Mensagem');}
    if(send){send.setAttribute('type','submit');
      send.setAttribute('aria-label','Enviar mensagem');
      send.title='Enviar';}
  });
  seguro('anexar-foto',function(){
    var plus=document.getElementById('plusBtn');
    var input=document.getElementById('input');
    if(!plus||plus.__zeusAnexar)return; plus.__zeusAnexar=true;
    plus.setAttribute('aria-label','Anexar foto'); plus.title='Anexar foto';
    var arq=document.createElement('input');
    arq.type='file'; arq.accept='image/*'; arq.style.display='none';
    document.body.appendChild(arq);
    plus.addEventListener('click',function(e){
      e.preventDefault(); e.stopPropagation(); arq.click();
    },true);
    arq.addEventListener('change',function(){
      var f=arq.files&&arq.files[0]; if(!f)return;
      var legenda=(input&&input.value.trim())||'Melhore esta foto que anexei';
      bolha('me',legenda+' [foto anexada: '+f.name+']');
      try{var url=URL.createObjectURL(f);
        var chat=document.querySelector('.chat');
        if(chat){var img=document.createElement('img');img.src=url;
          img.alt='Foto anexada';img.style.maxWidth='70%';
          img.style.borderRadius='14px';img.style.margin='4px 12px';
          chat.appendChild(img);chat.scrollTop=chat.scrollHeight;}
      }catch(_){}
      if(input)input.value='';
      /* conversa4: bytes de verdade (antes so o nome ia e o Zeus
         nao via a foto). Reduz p/ <=1024px jpeg e manda no
         contexto da proxima conversa-direta. */
      var enviarFoto=function(b64,mime){
        window.__zeusFotoPendente={nome:f.name,mime:mime||'image/jpeg',base64:b64};
        rotear(legenda+' [foto anexada na conversa: '+f.name+']');};
      try{
        var img=new Image(), url2=URL.createObjectURL(f);
        img.onload=function(){
          try{var esc=Math.min(1,1024/Math.max(img.width,img.height));
            var cv=document.createElement('canvas');
            cv.width=Math.round(img.width*esc); cv.height=Math.round(img.height*esc);
            cv.getContext('2d').drawImage(img,0,0,cv.width,cv.height);
            enviarFoto(cv.toDataURL('image/jpeg',0.82).split(',')[1],'image/jpeg');
          }catch(_){enviarFoto('','');}
          URL.revokeObjectURL(url2);};
        img.onerror=function(){enviarFoto('','');};
        img.src=url2;
      }catch(_){enviarFoto('','');}
      arq.value='';
    });
  });
  /* Conversa da casca entra DENTRO da caixa de chat da previa. */
  seguro('chat-da-casca',function(){
    var ultima='';
    window.addEventListener('message',function(e){
      var d=e&&e.data; if(!d||d.type!=='zeus:chat')return;
      var chave=(d.pergunta||'')+'|'+(d.resposta||'');
      if(chave===ultima)return; ultima=chave;
      if(d.pergunta)bolha('me',d.pergunta);
      if(d.resposta)bolha('zeus',d.resposta);
    });
  });
  function limparTranscricaoFix(t){
    var s=String(t||'').replace(/\s+/g,' ').trim(); if(!s)return s;
    var p=s.split(' ');
    for(var i=p.length-2;i>=1;i--){
      var suf=p.slice(i), resto=p.slice(0,i), ok=true;
      while(resto.length&&ok){
        var k=0;
        while(k<resto.length&&k<suf.length&&resto[k].toLowerCase()===suf[k].toLowerCase())k++;
        if(!k){ok=false;break;}
        resto=resto.slice(k);
      }
      if(ok&&!resto.length){s=suf.join(' ');break;}
    }
    return s.replace(/\b(\w+)( \1\b)+/gi,'$1').trim();
  }
  window.__zeusFixLimparTranscricao=limparTranscricaoFix;
  function bolha(quem,texto){
    seguro('bolha',function(){
      var chat=document.getElementById('chat'); if(!chat||!texto)return;
      var d=document.createElement('div'); d.className='msg '+quem;
      /* Reteste3 31/12: URL da fonte clicavel e visivel na bolha.
         DOM seguro (sem innerHTML): texto vira textNode, URL vira
         <a> de verdade; quebras do bloco Fontes preservadas. */
      d.style.whiteSpace='pre-wrap'; d.style.wordBreak='break-word';
      var partes=String(texto).split(/(https?:\/\/[^\s)\]]+)/g);
      partes.forEach(function(parte){
        if(/^https?:\/\//.test(parte)){
          var a=document.createElement('a');
          a.href=parte.replace(/[.,;]+$/,''); a.textContent=parte;
          a.target='_blank'; a.rel='noopener noreferrer';
          a.style.color='inherit'; a.style.textDecoration='underline';
          a.style.wordBreak='break-all';
          d.appendChild(a);
        }else if(parte){ d.appendChild(document.createTextNode(parte)); }
      });
      chat.appendChild(d); chat.scrollTop=chat.scrollHeight;
    });
  }
  /* Iris spotify-stream: resposta aparece frase a frase (linha a
     linha na fila nomeada), nao bolha inteira de uma vez; fala
     acompanha cada frase revelada. Vigia nao duplica. */
  function bolhaStream(quem,texto,aoFrase){
    var chat=document.getElementById('chat'); if(!chat||!texto){bolha(quem,texto);return;}
    var linhas=String(texto).split(/\n+/).filter(function(x){return x.trim();});
    var pedacos=[];
    linhas.forEach(function(l){
      var fs=l.match(/[^.!?]+[.!?]+["']?\s*|[^.!?]+$/g)||[l];
      fs.forEach(function(f,i){pedacos.push({txt:f.trim(),quebra:i===fs.length-1});});
    });
    if(pedacos.length<=1){bolha(quem,texto);if(aoFrase)aoFrase(texto);return;}
    var d=document.createElement('div'); d.className='msg '+quem;
    d.style.whiteSpace='pre-wrap'; d.style.wordBreak='break-word';
    chat.appendChild(d);
    window.__zeusStreamAte=Date.now()+pedacos.length*320+800;
    var i=0;
    (function proxima(){
      if(i>=pedacos.length){window.__zeusStreamAte=Date.now()+400;return;}
      var pc=pedacos[i++];
      d.appendChild(document.createTextNode(pc.txt+(pc.quebra?'\n':' ')));
      chat.scrollTop=chat.scrollHeight;
      if(aoFrase)aoFrase(pc.txt);
      setTimeout(proxima,320);
    })();
  }
  window.__zeusFixBolhaStream=bolhaStream;
  function status(t){seguro('status',function(){
    var s=document.getElementById('statusText'); if(s)s.textContent=t;});}
  /* v50 verdade curta na tela quando a voz falha de vez (throttle
     60s; a vigia global nao tenta falar este aviso, sem loop) */
  /* Danilo 30/12: resposta aparece UMA vez no chat. Voz indisponivel
     nao vira bolha nova a cada resposta ("A resposta esta escrita aqui
     em cima" repetida): so status discreto, sem pedir codigo. A voz do
     aparelho ja e tentada antes (falarAparelho) quando ha fala. */
  function avisarFalhaVoz(motivo){
    var m=String(motivo||'').replace(/\s+/g,' ').trim().slice(0,70);
    telemetria('voz_falha_final',m||'sem motivo');
    /* v115: status tecnico cru (antonio:play AbortError...) nao e
       experiencia; detalhe fica na telemetria, tela simples/honesta. */
    status('voz indisponível agora — resposta no texto');}
  window.__zeusFixAvisarFalhaVoz=avisarFalhaVoz;
  /* v62 diagnostico visivel (Danilo 11:18): erro na propria tela, em
     portugues simples, com etapa+nome exato+o que tentou em seguida.
     Fica registrado pra ele perguntar "qual foi o erro". Sem segredo,
     sem texto da fala, sem fingir sucesso. */
  var ultimoErro=null, ultimoErroBolhaTs=0, ultimoErroChave='';
  try{ultimoErro=JSON.parse(localStorage.getItem('zeusUltimoErro')||'null');}catch(e){}
  /* v74 (print Danilo 14:46): erro cru em ingles/JSON (HTTP 432
     Tavily) nunca vai pra bolha. Traduz pra portugues simples:
     etapa + o que aconteceu + tentativa seguinte. */
  function limparErroVisivel(txt){
    var t=String(txt||'');
    if(/non_sandbox_target/i.test(t))
      return 'a conta do TikTok logada aqui dentro do Zeus nao e a daniloemanuel1 autorizada; toca em Trocar conta, sai dela e entra com daniloemanuel1';
    if(/432|429|exceeds your plan|quota|rate.?limit/i.test(t))
      return 'o limite do plano gratuito da busca estourou';
    if(/\{|\}|"detail"|"error"|HTTP \d{3}|This request|failed|timeout/i.test(t))
      return 'a fonte nao respondeu do jeito esperado';
    return t.slice(0,160);
  }
  window.__zeusFixLimparErro=limparErroVisivel;
  function registrarErro(etapa,nome,detalhe,tentou,mostrar){
    ultimoErro={etapa:String(etapa||''),nome:limparErroVisivel(nome||'erro'),
      detalhe:limparErroVisivel(detalhe||''),tentou:String(tentou||''),ts:Date.now()};
    try{localStorage.setItem('zeusUltimoErro',JSON.stringify(ultimoErro));}catch(e){}
    telemetria('erro_'+ultimoErro.etapa.replace(/[^a-z0-9]+/gi,'_').slice(0,30),ultimoErro.nome);
    if(mostrar===false)return ultimoErro;
    var chave=ultimoErro.etapa+'|'+ultimoErro.nome, agora=Date.now();
    if(chave===ultimoErroChave&&agora-ultimoErroBolhaTs<15000)return ultimoErro;
    ultimoErroChave=chave; ultimoErroBolhaTs=agora;
    bolha('zeus','Erro na etapa '+ultimoErro.etapa+': '+ultimoErro.nome+
      (ultimoErro.detalhe?' — '+ultimoErro.detalhe:'')+
      (ultimoErro.tentou?'. Tentei em seguida: '+ultimoErro.tentou+'.':''));
    return ultimoErro;
  }
  window.__zeusFixRegistrarErro=registrarErro;
  window.__zeusFixUltimoErro=function(){return ultimoErro;};
  function textoUltimoErro(){
    if(!ultimoErro)return 'Nenhum erro registrado aqui ainda. Se algo falhar, eu mostro na tela na hora.';
    return 'O último erro foi na etapa '+ultimoErro.etapa+': '+ultimoErro.nome+
      (ultimoErro.detalhe?', '+ultimoErro.detalhe:'')+
      (ultimoErro.tentou?'. Eu tentei em seguida: '+ultimoErro.tentou+'.':'.');
  }
  window.__zeusFixTextoUltimoErro=textoUltimoErro;
  /* v35 (print 20:30 clima): resposta ja na bolha mas avatar preso em
     'trabalhando no computador' e sem ler. Ao entregar resposta final:
     limpar estado pensando/trabalhando na hora. */
  function limparPensando(){
    seguro('limpar-pensando',function(){
      var ph=document.getElementById('phone');
      if(ph&&ph.dataset&&(ph.dataset.state==='working'||ph.dataset.state==='thinking'))
        ph.dataset.state='idle';
      status('te esperando');
    });
  }
  window.__zeusFixLimparPensando=limparPensando;

  /* Pareamento: so pra voz (STT/TTS do servidor). Aceita colar a
     mensagem inteira do Telegram; erro fica visivel na caixinha. */
  /* Danilo 30/12: NUNCA pedir codigo de pareamento. Sem token, a
     voz e a do aparelho e o texto responde na tela. */
  function pedirPareamento(){
    var caixa=document.getElementById('zeusParearCaixa');
    if(caixa)try{caixa.remove();}catch(e){}
    return Promise.resolve(false);
  }
  window.__zeusFixPedirPareamento=pedirPareamento;

  /* 2) Uma voz so: speechSynthesis da previa vira TTS Jarvis do
     servidor. Sem parear, silencio + texto na tela (nunca a voz
     feminina/desconhecida do aparelho). */
  var filaTts=[], tocandoTts=false, ultimoTts='', ultimoTtsTs=0, ultimoTtsTocouTs=0, cacheTts={};
  /* v62 RAIZ voz muda (Danilo 20/12 11:12, v61): falando() era
     tocandoTts, ou seja "aceitei a fala e estou baixando o /tts".
     O barge-in por NIVEL (musica do Spotify na caixa, ambiente, a
     propria voz dele terminando) media o eco nesse janela sem som
     nenhum, passava do limiar e calarTudo() matava a fila ANTES do
     primeiro som; a vigia ja tinha marcado a bolha como falada e o
     dedupe guardava o texto: resposta rapida escrita, voz zero, sem
     aviso e sem retry. Agora nivel so cala som AUDIVEL de verdade,
     fetch tem timeout, fallback mudo avisa falha e Donato repete, e
     fala que nunca soou nao fica marcada como falada. */
  var fallbackAudivel=false, filaTtsDesde=0, falaAceitaTexto='';
  /* v65 baixarTts GLOBAL (pre-busca fora do proximo + tocar usam a
     mesma promessa/cache). Retry interno 1x em rede/5xx: falha
     passageira nao vira erro na tela nem buraco na fala. 403 nao
     repete (pareamento vencido, verdade na tela). Cache por
     texto+bravo, teto de 40 entradas. */
  function baixarTtsGlobal(txt,bravo,prioridade){
    var chave=(bravo?'B:':'N:')+txt;
    if(cacheTts[chave])return Promise.resolve(cacheTts[chave]);
    function tentativa(){
      var ctrl=(typeof AbortController!=='undefined')?new AbortController():null;
      var timerCtrl=ctrl?setTimeout(function(){try{ctrl.abort();}catch(e){}},prioridade?9000:30000):null; /* v107 prioritario: servidor tem prazo 6s; abortar aos 9s e repetir acerta o cache dele. Normal segue 30s (fila+3 tentativas) */
      return fetch(url()+'/tts',{method:'POST',
        headers:{'Content-Type':'application/json','X-Zeus-Token':token(),
          'X-Zeus-Interaction-Id':zeusInteractionId()},
        signal:ctrl?ctrl.signal:undefined,
        body:JSON.stringify({texto:txt,bravo:!!bravo,prioridade:!!prioridade,interaction_id:zeusInteractionId()})})
      .then(function(r){if(timerCtrl)clearTimeout(timerCtrl);return r;},
            function(e){if(timerCtrl)clearTimeout(timerCtrl);throw e;})
      .then(function(r){if(!r.ok){return r.json().catch(function(){return {};}).then(function(d){var e=new Error('tts '+r.status);e.status=r.status;e.detalhe=(d&&d.detalhe)||'';throw e;});}return r.blob();}) /* v67 detalhe exato do servidor vai pra tela, nao so o numero */
      .then(function(b){
        if(!b||!b.size)throw new Error('tts vazio');
        /* v66: blob que nao e MP3 (erro disfarcado de 200, cache
           envenenado) morria no player como erro-no-audio sem causa.
           Confere a assinatura; invalido cai no retry de download e
           nunca chega ao elemento. Tipo forcado audio/mpeg: blob sem
           tipo o WKWebView recusa como fonte nao suportada. */
        function tipado(x){try{return (x.type==='audio/mpeg'||typeof Blob==='undefined')?x:new Blob([x],{type:'audio/mpeg'});}catch(e){return x;}}
        var cabeca=b.slice?b.slice(0,3):b;
        if(!cabeca.arrayBuffer)return tipado(b);
        return cabeca.arrayBuffer().then(function(ab){
          var h=new Uint8Array(ab);
          var mp3=(h[0]===0x49&&h[1]===0x44&&h[2]===0x33)||
                  (h[0]===0xff&&(h[1]===0xfb||h[1]===0xf3||h[1]===0xf2));
          if(!mp3)throw new Error('tts nao-mp3');
          return tipado(b);
        });
      });
    }
    /* v67 retry espacado: 350ms caia no mesmo estrangulamento do
       servico gratis e multiplicava websocket. Agora 1,2s e 3s. */
    /* v75: 2 tentativas de download (era 3): 3 cliente x 3 servidor
       x 3 rodadas de pedaco = ate 27 sinteses e minutos de espera
       antes de parar a leitura. Quem insiste e a rodada do pedaco. */
    var prom=tentativa().catch(function(e){
      if(e&&e.status===403)throw e;
      return new Promise(function(res){setTimeout(res,prioridade?150:800);}).then(tentativa); /* v105 retry prioritario sem espera */
    }).then(function(b){
      var chaves=Object.keys(cacheTts);
      if(chaves.length>40)chaves.slice(0,chaves.length-40).forEach(function(k){delete cacheTts[k];});
      cacheTts[chave]=b; return b;});
    cacheTts[chave]=prom;
    prom.catch(function(){if(cacheTts[chave]===prom)delete cacheTts[chave];});
    return prom;
  }
  window.__zeusFixBaixarTts=baixarTtsGlobal;
  /* v107 aquece o ACK EXATO do servidor ('Ja te respondo.', sem
     acento): a v105 aquecia 'Já te respondo.' e o cache (cliente e
     servidor) nunca acertava a fala real -- medido 30/12: ACK frio
     1,00s, ACK em cache 0,00s. Com o texto igual, o primeiro som da
     cadeia longa sai do cache na hora. */
  var FRASE_ACK_VOZ='Ja te respondo.';
  function aquecerAckVoz(){try{if(pareado()&&!cacheTts['N:'+FRASE_ACK_VOZ])baixarTtsGlobal(FRASE_ACK_VOZ,false,true).catch(function(){});}catch(e){}}
  setTimeout(aquecerAckVoz,300);
  seguro('ack-reaquecer',function(){document.addEventListener('visibilitychange',function(){if(!document.hidden)aquecerAckVoz();});});
  function falandoAudivel(){
    var a=document.getElementById('vozPlayer');
    if(a&&!a.paused&&!a.ended&&a.currentTime>0)return true;
    return fallbackAudivel;
  }
  window.__zeusFixFalandoAudivel=falandoAudivel;
  /* v50 textoPendenteFala declarado no topo, persistido no aparelho */
  var textoFalando='', geracaoTts=0; /* v31 barge-in: texto atual p/ separar eco da voz do Danilo */
  /* v58 persona: fala natural despojada do Olimpo, sem template
     robotico. So a FALA muda; bolha na tela fica como a previa pos. */

  /* v63 voz da previa Zeus novo, copiada literal onde da
     (ts-spaces/zeus-novo-previa/index.html maleVoices/pickVoice/
     scoreVoice/falaFluida/deviceSpeak): a MELHOR possivel, de HOMEM,
     mais grave, mais moderna e o mais natural possivel. Pontuacao:
     pt-BR > neural/natural > premium/enhanced/wavenet/studio >
     online > nome masculino conhecido de voz grave. Feminina ou
     desconhecida NUNCA entra. Unica adaptacao: exclui o Felipe
     sintetico __zeusFake que o fix injeta na lista (ele nao e voz
     real do aparelho; sem homem real, quem fala e a voz Antonio
     Antonio do servidor). */
  var MALE_PREVIA=/ant[oô]nio|felipe|ricardo|thiago|tiago|daniel|jo[aã]o|lucas|fernando|carlos|paulo|rafael|bruno|diego|andr[eé]|marcos|rodrigo|vin[ií]cius|gabriel|pedro|miguel|arthur|bernardo|heitor|davi|lorenzo|joaquim|f[aá]bio|humberto|donato|j[uú]lio|nicolau|val[eé]rio|duarte|male|homem|masculin/i;
  var FEMALE_PREVIA=/luciana|francisca|thalita|maria|ana|joana|catarina|fernanda|juliana|camila|vit[oó]ria|brenda|elza|giovanna|leila|let[ií]cia|manuella|m[oô]nica|paloma|yara|raquel|in[eê]s|google portugu[eê]s|female|mulher|feminin/i;
  var GRAVE_PREVIA=/ant[oô]nio|felipe|ricardo|thiago|humberto|donato|joaquim|fernando/i;
  function scoreVoicePrevia(v){
    var sc=/^pt[-_]BR/i.test(v.lang||'')?50:22;
    if(/neural|natural/i.test(v.name))sc+=42;          /* moderna: a mais natural */
    if(/wavenet|studio|journey/i.test(v.name))sc+=36;
    if(/premium|enhanced/i.test(v.name))sc+=30;
    if(/online/i.test(v.name))sc+=12;
    if(GRAVE_PREVIA.test(v.name))sc+=10;               /* timbre de homem grave */
    if(v.localService)sc+=2;                           /* desempate, nao manda */
    return sc;
  }
  function maleVoicesPrevia(){
    if(!('speechSynthesis' in window)||!window.speechSynthesis.getVoices)return [];
    return (window.speechSynthesis.getVoices()||[]).filter(function(v){
      return !v.__zeusFake&&/^pt/i.test(v.lang||'')&&MALE_PREVIA.test((v.name||'')+' '+(v.voiceURI||''))&&!FEMALE_PREVIA.test((v.name||'')+' '+(v.voiceURI||''));
    }).sort(function(a,b){return scoreVoicePrevia(b)-scoreVoicePrevia(a);});
  }
  var lockedVoicePrevia=null, voiceManualPrevia=false;
  /* v64 causa print 12:24: sem homem pt o erro era mostrar=false e a
     tela so mostrou o AbortError da voz Antonio. Motivo do aparelho fica
     guardado e entra no erro final; lista pt real vai no detalhe. */
  var motivoAparelho='', vozesPtReais='', semHomemConhecido=false, listaVozesVazia=false, jaEsperouVozes=false;
  function resumirVozesPt(){
    var vs=[]; try{vs=(window.speechSynthesis.getVoices&&window.speechSynthesis.getVoices())||[];}catch(e){}
    var pt=vs.filter(function(v){return !v.__zeusFake&&/^pt/i.test(v.lang||'');});
    listaVozesVazia=!vs.length;
    vozesPtReais=pt.map(function(v){return v.name+' '+v.lang;}).join(', ')||(vs.length?'nenhuma voz pt':'lista de vozes vazia');
    return vozesPtReais;}
  window.__zeusFixVozesPtReais=function(){return resumirVozesPt();};
  function pickVoicePrevia(){
    var vs=maleVoicesPrevia();
    if(!vs.length){
      /* v64 lista atual COM vozes e sem homem = homem nao esta no
         aparelho agora; voz travada antiga nao conta (era ela que
         fazia a v63 tentar synth em vez de ir pra voz Antonio). Lista
         vazia = carga atrasada, mantem a travada da previa. */
      var reais=[]; try{reais=((window.speechSynthesis.getVoices&&window.speechSynthesis.getVoices())||[]).filter(function(v){return !v.__zeusFake;});}catch(e){}
      if(reais.length){lockedVoicePrevia=null;return null;}
      return lockedVoicePrevia&&MALE_PREVIA.test(lockedVoicePrevia.name)?lockedVoicePrevia:null;}
    if(!lockedVoicePrevia||(!voiceManualPrevia&&scoreVoicePrevia(vs[0])>scoreVoicePrevia(lockedVoicePrevia)))
      lockedVoicePrevia=vs[0];
    return lockedVoicePrevia;
  }
  window.__zeusFixMaleVoicesPrevia=maleVoicesPrevia;
  window.__zeusFixPickVoicePrevia=pickVoicePrevia;
  window.__zeusFixScoreVoicePrevia=scoreVoicePrevia;
  /* Neurolinguistica da entrega, literal da previa: so o FALADO muda;
     sem hesitacao, sem reticencia arrastada, frase fechada e direta. */
  function falaFluidaPrevia(t){
    var x=(' '+t+' ')
      .replace(/\s*[—–]\s*/g,', ')
      .replace(/\.\.\.|…/g,'.')
      .replace(/\b(hmm+|ãh+|éh+|ahn+)\b[,.]?\s*/gi,'')
      .replace(/([.!?])\1+/g,'$1')
      .replace(/\s+([,.!?])/g,'$1')
      .replace(/\s+/g,' ').trim();
    if(x&&!/[.!?]$/.test(x))x+='.';
    return x;
  }
  window.__zeusFixFalaFluidaPrevia=falaFluidaPrevia;
  /* pitch/ritmo literais da previa: vozTom=1 (ja nasce mais grave),
     vozRitmo=0; bravo mais grave e determinado. */
  var vozTomPrevia=1, vozRitmoPrevia=0;
  function pitchAtualPrevia(bravo){return bravo?0.9:1.0;} /* Iris v134 amostra aprovada Danilo: pitch natural 1.0, bravo 0.9 */
  function ritmoAtualPrevia(bravo){return bravo?1.05:1.0;} /* Iris v134 ritmo natural 1.0, bravo 1.05 */
  /* Pedacos por FRASE inteira ate 170, literal do deviceSpeak da
     previa: a voz emenda sem buraco e sem cortar palavra. */
  function pedacosPrevia(clean){
    var frases=clean.match(/[^.!?]+[.!?]+["']?\s*|[^.!?]+$/g)||[clean];
    var chunks=[], atual='';
    frases.forEach(function(f){
      f=f.trim(); if(!f)return;
      while(f.length>170){
        var corte=f.lastIndexOf(', ',170);
        if(corte<70)corte=f.lastIndexOf(' ',170);
        if(corte<70)corte=170;
        if(atual){chunks.push(atual);atual='';}
        chunks.push(f.slice(0,corte+1).trim());
        f=f.slice(corte+1).trim();
      }
      if(atual&&(atual.length+f.length+1)>170){chunks.push(atual);atual=f;}
      else atual=atual?atual+' '+f:f;
    });
    if(atual)chunks.push(atual);
    if(!chunks.length)chunks=[clean];
    return chunks;
  }
  window.__zeusFixPedacosPrevia=pedacosPrevia;
  /* v68 personalidade de amigo (Danilo 20/12 13:30, v67 aprovada
     "agora sim"): noticia e resposta longa nao saem como robo lendo
     manchete nem relatorio. Zeus conta como amigo: abertura natural
     variada (nunca a mesma seguida), o fato intacto com fonte quando
     ela ja vem no texto, opiniao curta marcada como opiniao e um
     gancho de conversa. Resposta simples (clima, saldo, hora,
     confirmacao) continua direta, sem encher linguica. Nada de
     palavra magica: o tema e lido do sentido do texto. */
  var amigoUltimaAbertura=-1, amigoUltimoGancho=-1, amigoVez=0;
  function amigoEscolher(pool,ultimo){
    amigoVez++;
    var i=(amigoVez+pool.length)%pool.length;
    if(i===ultimo)i=(i+1)%pool.length;
    return i;
  }
  function personalidadeAmigo(x){
    var t=String(x||'').trim();
    if(t.length<90)return t; /* simples e direto: nao mexe */
    var n=t.toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g,'');
    /* ja contado como amigo (servidor v68 ou abertura natural): nao
       embrulha duas vezes */
    if(/^(viu|olha so|rapaz|cara|entao|pois e|deixa eu te contar|seguinte|mano)\b/.test(n))return t;
    /* clima/saldo/hora/confirmacao longos seguem diretos */
    if(/\b(graus|saldo|meta do dia|posicao|mandei|pronto|tocando)\b/.test(n)&&
       !/\b(noticia|baleia|guerra|etf|mercado|bitcoin|cripto|dolar|juros|petroleo|bolsa)\b/.test(n))return t;
    var tema=null;
    if(/\b(baleia|usdt|tether|stablecoin|carteira|exchange)\b/.test(n))tema='baleia';
    else if(/\b(guerra|hormuz|iran|israel|ucrania|russia|missil|ataque|petroleo)\b/.test(n))tema='guerra';
    else if(/\b(etf|blackrock|fundo|institucional|fluxo)\b/.test(n))tema='etf';
    else if(/\b(bitcoin|btc|cripto|mercado|bolsa|dolar|juros|inflacao|fed|banco central)\b/.test(n))tema='mercado';
    else if(/\b(noticia|segundo|de acordo|anunciou|declarou|governo|presidente)\b/.test(n))tema='noticia';
    if(!tema)return t; /* sem tema de noticia, nao forca personalidade */
    var aberturas=['Viu o que rolou?','Olha só isso.','Rapaz, segura essa.',
      'Deixa eu te contar uma coisa.','Seguinte, presta atenção nisso.',
      'Cara, olha essa.','Pois é, rolou uma coisa aí.'];
    var opinioes={
      baleia:['Pra mim o recado é esse: baleia não movimenta à toa, isso mexe com a liquidez do mercado.',
        'Na minha leitura, quando baleia mexe assim, é posicionamento, não passeio.'],
      guerra:['Pra mim o ponto é o risco: esse tipo de tensão mexe com petróleo e deixa o mercado inteiro nervoso.',
        'Na minha leitura, enquanto isso não esfria, o mercado anda pisando em ovos.'],
      etf:['Pra mim isso é dinheiro grande entrando pela porta da frente, e fluxo assim costuma puxar o preço junto.',
        'Na minha leitura, fluxo de fundo não é boato de rede social: é grana de verdade se posicionando.'],
      mercado:['Pra mim o que importa é o efeito disso no bolso: mexe com dólar, juros e com o nosso trade junto.',
        'Na minha leitura, isso aí não é ruído, é o tipo de coisa que muda o humor do mercado.'],
      noticia:['Pra mim vale ficar de olho, porque notícia assim costuma ter desdobramento.',
        'Na minha leitura, o fato é esse; o resto é esperar o próximo capítulo.']};
    var ganchos=['Quer que eu fique de olho nisso pra você?',
      'Faz sentido pra você ou quer que eu destrinche?',
      'Quer que eu acompanhe e te avise se virar?',
      'Isso muda alguma coisa no que você tava pensando?'];
    var ia=amigoEscolher(aberturas,amigoUltimaAbertura); amigoUltimaAbertura=ia;
    var io=amigoEscolher(opinioes[tema],-1);
    var ig=amigoEscolher(ganchos,amigoUltimoGancho); amigoUltimoGancho=ig;
    var fato=t.charAt(0).toUpperCase()+t.slice(1);
    if(!/[.!?]$/.test(fato))fato+='.';
    return aberturas[ia]+' '+fato+' '+opinioes[tema][io]+' '+ganchos[ig];
  }
  window.__zeusFixPersonalidadeAmigo=personalidadeAmigo;
  function humanizarFala(t){
    var x=String(t||'').trim();
    x=x.replace(/^Danilo, n[aã]o consegui puxar o clima agora\. Pelo [uú]ltimo dado de hoje, tava (\d+) graus, (.+) aqui em Ipatinga\.$/i,
      'Olha, não consegui atualizar o clima agora. O último dado de hoje era $1 graus, com $2 aqui em Ipatinga.');
    x=x.replace(/^Danilo, aqui em Ipatinga t[aá] (\d+) graus agora, (.+)\./i,
      'Aqui em Ipatinga tá $1 graus agora, $2.');
    x=x.replace(/^Pronto, Danilo\. /,'Pronto. ');
    x=x.replace(/^Mandei no Slack #zeus: /,'Mandei lá no Slack: ');
    x=x.replace(/\bn[aã]o consegui puxar\b/gi,'não consegui atualizar');
    /* v59 metodo linguistico (Gemini 16-17/12 + atitude Olimpo):
       sem abertura mecanica, sem vocativo robotico, direto/curto */
    x=x.replace(/^(Com certeza|Claro|Entendi perfeitamente|Perfeitamente)[!.]?\s*/i,'');
    x=x.replace(/^Entendi, Danilo\. E a[ií], o que voc[eê] quer que eu fa[cç]a com isso\?$/i,'Fala o que é pra fazer com isso que eu executo.');
    x=x.replace(/, Danilo([.!?])/g,'$1');
    x=x.replace(/\bDanilo,\s*/g,'');
    x=x.replace(/\b(segundo minha mem[oó]ria|de acordo com meus registros),?\s*/gi,'');
    x=x.replace(/\bN[aã]o consegui falar agora\b/gi,'Minha voz falhou agora');
    /* v65 conversa fluida no caminho vivo: markdown/link/lista nao
       se fala; abertura e encerramento mecanicos saem da FALA */
    x=x.replace(/\*\*([^*]+)\*\*/g,'$1').replace(/\*([^*]+)\*/g,'$1')
      .replace(/`([^`]+)`/g,'$1').replace(/https?:\/\/\S+/g,'')
      .replace(/^\s*[-•]\s+/gm,'').replace(/^\s*\d+[.)]\s+/gm,'')
      .replace(/^(Olha,?\s+)?(aqui esta|segue|vejamos)[:,.]?\s*/i,'')
      .replace(/\s*(Se precisar de (mais )?alguma coisa|E so (me )?falar|Estou a disposicao|Qualquer coisa,? (me )?chama)[^.!]*[.!]?\s*$/i,'')
      .replace(/\s+/g,' ').trim();
    /* v76 menos robotico (Danilo 15:31): formalidade vira fala do
       dia a dia e frase longa quebra em curta com pausa. Fato,
       numero e fonte intactos. */
    x=x.replace(/^\s*#{1,6}\s*/gm,'')
      .replace(/\bportanto\b/gi,'então').replace(/\bcontudo\b/gi,'mas')
      .replace(/\balém disso\b/gi,'e outra').replace(/\bno entanto\b/gi,'mas')
      .replace(/\bvale ressaltar que\b/gi,'olha').replace(/\bo fato é que\s*/gi,'')
      .replace(/\bde acordo com\b/gi,'segundo');
    x=x.split(/(?<=[.!?])\s+/).map(function(f){
      while(f.length>110){var m=f.slice(45,110).match(/,\s+(mas|porque|então|e)\s+/);
        if(!m)break;var c=45+m.index;var resto=f.slice(c+2).trim();
        f=f.slice(0,c).trim()+'. '+(resto?resto.charAt(0).toUpperCase()+resto.slice(1):'');}
      return f;}).join(' ');
    /* v68: a fala final passa pela personalidade de amigo; texto ja
       contado pelo servidor nao e embrulhado de novo */
    return personalidadeAmigo(x);
  }
  window.__zeusFixHumanizarFala=humanizarFala;
  function tocarTts(u){
    /* v12: mesma frase repetida (previa + falarJarvis) fala UMA vez */
    var agora=Date.now(), txt=humanizarFala(String(u&&u.text||'').replace(/[😡⚡🍺💻]/g,'').trim())
      /* v76 so o FALADO: simbolo cru soa robotico; bolha intacta */
      .replace(/US\$\s*([\d.,]+)/g,'$1 dólares').replace(/R\$\s*([\d.,]+)/g,'$1 reais')
      .replace(/([\d.,]+)\s*%/g,'$1 por cento').replace(/#/g,'')
      .replace(/([A-Za-z0-9])_([A-Za-z0-9])/g,'$1 $2').replace(/\s*\/\s*/g,' barra ');
    /* v58 vigia (texto inteiro) x deviceSpeak (pedacos): contencao
       tambem e repeticao, senao fala dobrada ou dedupe mata a boa */
    var normTts=function(x){return String(x||'').toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g,'').replace(/\bdanilo\b/g,'').replace(/[^a-z0-9 ]/g,' ').replace(/\s+/g,' ').trim();};
    var nTxt=normTts(txt), nUlt=normTts(ultimoTts);
    /* v75: reset de fila >30s apagava a leitura inteira quando a
       sintese demorava (estrangulamento) = comecava tarde e nao
       terminava. Fila nunca e descartada por relogio. */
    if(txt&&ultimoTts&&(tocandoTts||agora-ultimoTtsTocouTs<10000)&&(txt===ultimoTts||(nTxt&&nTxt===nUlt))){ /* v75 contencao descartava a resposta longa inteira se ela contivesse a frase curta anterior = nao lia */
      setTimeout(function(){try{if(u.onend)u.onend({});}catch(e){}},30); return;
    }
    ultimoTts=txt; ultimoTtsTs=agora; falaAceitaTexto=txt;
    /* v24: fala por frases: primeira sai rapido, resto enfileira e
       le o texto TODO sem esperar gerar o audio inteiro. */
    /* v41 anti-lag REAL: corte duro por tamanho (antes 1a frase longa
       inteira esperava sintetizar tudo). 1o pedaco <=42 chars em
       fronteira de palavra, resto <=90; prefetch paralelo abaixo. */
    /* v63 aparelho primeiro: com homem pt no iPhone, pedacos da
       previa (frase inteira ate 170); sem ele, pedacos curtos da
       voz Antonio no servidor (1o <=42, resto <=90). */
    /* v65 Antonio unico: pedaco por FRASE (prosodia natural, sem
       corte robotico de 42/90 no meio da ideia). 1a frase ate 70
       chars pra primeira voz sair rapido; resto ate 140, que o
       servidor sintetiza em ~3-6s enquanto o anterior toca. */
    var pedacos=[], frases65=falaFluidaPrevia(txt).match(/[^.!?]+[.!?]+["']?\s*|[^.!?]+$/g)||[txt];
    frases65.forEach(function(f){
      f=f.trim(); if(!f)return;
      /* v72 atraso na fala (Danilo 14:27): 1o pedaco <=44 chars
         sintetiza e volta rapido (era 60); resto <=90 (era 110),
         cada um sintetiza em menos tempo que o anterior toca. */
      var lim65=pedacos.length===0?16: /* v105 primeiro som: 1o pedaco curto sintetiza ja */(pedacos.length===1?60:80); /* v86 restaura v75 aprovado: 1o <=28 sai rapido */ /* v75 1o <=28 sai rapido, 2o <=60, resto <=80 sintetiza dentro do tempo que o anterior toca */
      while(f.length>lim65){
        var corte=f.lastIndexOf(', ',lim65-2); /* v86 garante pedaco <=lim65 com a virgula */
        if(corte<8)corte=f.lastIndexOf(' ',lim65-2);
        if(corte<8)corte=lim65-2;
        var ped76=f.slice(0,corte+1).trim(); if(!/[,;:]$/.test(ped76))ped76+=','; pedacos.push(ped76); f=f.slice(corte+1).trim(); /* v76 pausa no corte: prosodia de gente, nao leitura corrida */
        lim65=pedacos.length===1?60:80;
      }
      if(f){
        var ult=pedacos[pedacos.length-1];
        if(ult&&pedacos.length>2&&(ult.length+f.length+1)<=80)pedacos[pedacos.length-1]=ult+' '+f;
        else pedacos.push(f);
      }
    });
    if(!pedacos.length)pedacos=[txt];
    if(pedacos.length>1){
      pedacos.forEach(function(ped,i){
        filaTts.push({text:ped,bravo:!!u.bravo,__primeiro:i===0,__zeusVigia:!!u.__zeusVigia,
          onstart:i===0?u.onstart:null,
          onend:i===pedacos.length-1?u.onend:null,
          onerror:(i===0||i===pedacos.length-1)?u.onerror:null});
      });
    }else filaTts.push(u);
    /* v65 pre-busca imediata: os 2 primeiros pedacos baixam ja ao
       enfileirar (semaforo do servidor e 2, sem rajada alem disso);
       quando o 1o toca, o 2o ja esta a caminho/pronto: sem buraco. */
    /* v72: pre-busca SO o 1o pedaco novo de imediato (prioridade
       total pro comeco da fala; o 2o competia no espacamento do
       servidor e atrasava o 1o). Pedacos novos, nao a cabeca da
       fila velha. Chave de cache certa: N:/B: (era q.text, miss
       sempre). O pipeline enche depois que o 1o comeca a tocar. */
    if(pareado()&&semHomemConhecido){var q0=filaTts[ /* Iris v134 sem pre-busca TTS no caminho nativo; so aquece reserva conhecida */filaTts.length-(pedacos.length>1?pedacos.length:1)];
      if(q0&&q0.text&&!cacheTts[(q0.bravo?'B:':'N:')+q0.text])seguro('tts-prebusca72',function(){
        baixarTtsGlobal(String(q0.text),!!q0.bravo,true).catch(function(){});});} /* v86 restaura v75: so 1o pedaco prioritario, sem rajada */
    if(tocandoTts)return; tocandoTts=true; filaTtsDesde=Date.now();
    var minhaGeracao=geracaoTts;
    (function proximo(){
      if(minhaGeracao!==geracaoTts)return; /* v31 calado: fila velha nao avanca */
      var atual=filaTts.shift();
      if(!atual){tocandoTts=false;textoFalando='';
        try{if(auto&&navigator.audioSession)navigator.audioSession.type='play-and-record';}catch(e){}
        /* Hefesto mic v174: Zeus calou = volta a escutar sozinho */
        try{if(auto&&!micMudo&&!gravando)setTimeout(function(){if(auto&&!gravando)sessaoEscuta();},250);}catch(e){}
        return;}
      textoFalando=String(atual.text||'');
      try{if(navigator.audioSession)navigator.audioSession.type='playback';}catch(e){} /* v49 sessao alto-falante ja no inicio, nao so apos baixar */
      /* v49 RAIZ mudo: a previa vigia synth.speaking e em 2,4s chama
         cancel() se nao comecou; quem fala e o TTS do servidor, entao
         avisa onstart JA ao aceitar a fala, senao o watchdog da
         previa mata a fila enquanto o /tts ainda baixa. */
      var avisouStart=false;
      function avisarStart(){if(!avisouStart){avisouStart=true;if(atual.onstart)try{atual.onstart({});}catch(e){}}}
      avisarStart();
      var avancou=false;
      function avancar(){if(avancou||minhaGeracao!==geracaoTts)return;avancou=true;proximo();}
      /* v62: os dois caminhos falharam = guarda a fala pro proximo
         toque (liberarAudio fala sozinho) e avisa; nunca termina so
         escrito em silencio. */
      function falharDeVez(motivo,erro){
        ultimoTts='';ultimoTtsTs=0;
        /* v72 pendente = pedaco atual + resto da fila (o que falta
           ler), nao a resposta inteira de novo nem pulo calado */
        guardarFalaPendente([String(atual.text||'')].concat(
          filaTts.map(function(q){return String(q.text||'');})).join(' ').trim()||
          String(u&&u.text||''));
        playerDesbloqueado=false; /* proximo gesto destrava de novo */
        avisarFalhaVoz(motivo);
        /* v62 onerror na previa vira blocked()->"toca no telefoninho
           pra eu falar" mesmo depois de ele ja ter tocado/falado.
           Falha ja foi avisada+guardada aqui: previa recebe onend;
           so a vigia (retry proprio) recebe onerror. */
        if(atual.__zeusVigia&&atual.onerror)atual.onerror(erro||{error:'tts'});
        else if(atual.onend)atual.onend({});
        /* v72: NAO avancar pulando o pedaco que falhou. A fila para
           aqui; o restante ficou guardado pendente e sai inteiro no
           proximo toque/retry da vigia. Pular era o nao-le-toda. */
        filaTts=[]; tocandoTts=false; textoFalando='';
      }
      /* v62: fallback do aparelho que nao comeca (synth mudo do
         WKWebView) nao conta como falado: Donato de novo 1x, depois
         pendente+aviso. */
      /* v63 ORDEM NOVA (Danilo 12:09): voz da previa no aparelho
         PRIMEIRO; Antonio do servidor so reserva se nao houver
         homem pt no iPhone ou a fala nao comecar. Erro visivel
         especifico em cada trava; falha dos dois guarda pendente. */
      function tentarAparelhoPrimeiro(){
        /* v65 decisao Danilo 12:43: Antonio direto, sempre. Voz do
           telefone nao entra nem como reserva: era ela (lista so
           Luciana/vazia no WKWebView) que gerava espera, erro
           visivel e intermitencia a cada pedaco. */
        tentarServidor(); return true;
      }
      var chaveCache=String(atual.text||'');
      function baixarTts(txt){return baixarTtsGlobal(txt,!!atual.bravo,!!atual.__primeiro);}
      function prebuscarProximo(n){
        /* v72: 1 a frente enquanto baixa o atual; 2 a frente depois
           que o atual COMECA a tocar (pipeline cheio durante a fala,
           sem rajada no inicio que estrangula o Antonio, licao v67:
           servidor espacado 0,9s + semaforo 2 + dedupe intactos) */
        if(!pareado())return;
        filaTts.slice(0,n||1).forEach(function(prox){
          if(prox&&prox.text)seguro('tts-prefetch',function(){
            baixarTtsGlobal(String(prox.text),!!prox.bravo).catch(function(){});});});
      }
      function tentarServidor(){
        if(!pareado()||modoStreamlit()){
          /* Streamlit/pagina direta (Danilo 30/12 21:01, sem voz):
             aparelho primeiro frase a frase; se nao falar (sem voz
             masculina pt / synth mudo), voz Antonio do servidor com
             o token curto. Sucesso AVANCA a fila (antes travava).
             Status voz indisponivel so se os dois falharem. */
          /* v115 chunk certo: so o pedaco atual da fila (antes
             u.text inteiro em cada pedaco = repeticao/download longo/
             corrida). Fila serializada: token por tentativa, evento
             velho ignorado, AbortError de troca de src retenta o
             MESMO pedaco (blob->data URL), nunca declara falha da
             fala atual nem pula pra reserva na primeira abortada. */
          var txtAparelho=String(atual.text||'');
          var tentouAparelho=false;
          function aparelhoReserva(motivoAntonio){
            if(tentouAparelho||avancou||minhaGeracao!==geracaoTts)return;
            tentouAparelho=true;
            telemetria('voz_aparelho_reserva',String(motivoAntonio||'').slice(0,60));
            var ok=false;
            try{ok=falarAparelho(txtAparelho,!!atual.bravo,
              function(){avancar();},
              function(){falharDeVez('antonio:'+String(motivoAntonio||'falhou')+' aparelho:'+String(motivoAparelho||'falhou'),{error:'voz'});});}catch(e){}
            if(!ok)falharDeVez('antonio:'+String(motivoAntonio||'falhou')+' aparelho:'+String(motivoAparelho||'sem voz masculina pt'),{error:'voz'});
          }
          /* Iris v134 voz nativa (Danilo aprovou amostra 31/12):
             aparelho PRIMEIRO frase a frase, sem esperar TTS servidor;
             Antonio so reserva se nao houver voz masculina pt-BR ou a
             fala nativa nao comecar. Feminina nunca entra. */
          var tentouAntonio=false;
          function antonioReserva(motivoAparelho2){
            if(tentouAntonio||avancou||minhaGeracao!==geracaoTts)return;
            tentouAntonio=true;
            if(!pareado()){falharDeVez('aparelho:'+String(motivoAparelho2||motivoAparelho||'sem voz masculina pt')+' antonio:sem token',{error:'voz'});return;}
            telemetria('antonio_reserva',String(motivoAparelho2||'').slice(0,60));
          baixarTtsGlobal(txtAparelho,!!atual.bravo,true).then(function(b){
            var a=document.getElementById('vozPlayer')||new Audio();
            instalarDonoUnicoVozPlayer();
            try{if(navigator.audioSession)navigator.audioSession.type='playback';}catch(e){}
            var fim=false, tocou=false, tentativa=0, urlAtual=null;
            function vigente(t){return t===tentativa&&!fim&&!avancou&&minhaGeracao===geracaoTts;}
            function acabou(){if(fim)return;fim=true;ultimoTtsTocouTs=Date.now();avancar();}
            function tentarTocar(src,t){
              if(!vigente(t))return;
              comVozPlayerInterno(function(){
                try{a.setAttribute('playsinline','');}catch(e){}
                a.onplaying=function(){if(!vigente(t))return;tocou=true;ultimoTtsTocouTs=Date.now();telemetria('tts_play_ok');};
                a.onended=function(){if(!vigente(t))return;acabou();};
                a.onerror=function(){if(!vigente(t)||tocou)return;
                  if(t===0){retryDataUrl();return;}
                  fim=true;falharDeVez('antonio:player erro aparelho:'+String(motivoAparelho||'falhou'),{error:'voz'});};
                a.src=src; a.volume=1.0; a.muted=false;
              });
              var pr=comVozPlayerInterno(function(){return a.play();});
              if(pr&&pr.catch)pr.catch(function(e){
                if(!vigente(t)||tocou)return;
                if(e&&e.name==='AbortError'){
                  /* troca de src/pausa abortou ESTE play: retenta o
                     mesmo pedaco uma vez, sem perder a frase. */
                  telemetria('tts_abort_retry');
                  if(t===0){retryDataUrl();return;}
                  setTimeout(function(){if(vigente(t)&&!tocou){
                    var p2=comVozPlayerInterno(function(){return a.play();});
                    if(p2&&p2.catch)p2.catch(function(){if(vigente(t)&&!tocou){fim=true;falharDeVez('antonio:play AbortError aparelho:'+String(motivoAparelho||'falhou'),{error:'voz'});}});}},350);
                  return;}
                if(t===0){retryDataUrl();return;}
                fim=true;falharDeVez('antonio:play '+((e&&e.name)||'rejeitado')+' aparelho:'+String(motivoAparelho||'falhou'),{error:'voz'});});
              setTimeout(function(){if(vigente(t)&&!tocou){
                if(a.currentTime>0&&!a.paused){tocou=true;return;}
                if(t===0){retryDataUrl();return;}
                fim=true;falharDeVez('antonio:audio nao comecou aparelho:'+String(motivoAparelho||'falhou'),{error:'voz'});}},5000);
            }
            function retryDataUrl(){
              tentativa=1; tocou=false;
              telemetria('tts_player_retry_dataurl');
              function viaBlob(){urlAtual=URL.createObjectURL(b);tentarTocar(urlAtual,1);}
              try{
                if(typeof FileReader==='undefined'){viaBlob();return;}
                var fr=new FileReader();
                fr.onload=function(){urlAtual=String(fr.result||'');tentarTocar(urlAtual,1);};
                fr.onerror=function(){viaBlob();};
                fr.readAsDataURL(b);
              }catch(e){viaBlob();}
            }
            urlAtual=URL.createObjectURL(b);
            tentarTocar(urlAtual,0);
            setTimeout(acabou,8000+txtAparelho.length*160);
          }).catch(function(e){
            falharDeVez('antonio:tts '+((e&&e.status)||(e&&e.message)||'erro')+' aparelho:'+String(motivoAparelho||'falhou'),{error:'voz'});});
          }
          telemetria('voz_nativa_primeiro');
          var okNativa=false;
          try{okNativa=falarAparelho(txtAparelho,!!atual.bravo,
            function(){avancar();},
            function(){antonioReserva(motivoAparelho||'nao comecou');});}catch(e){}
          if(!okNativa)antonioReserva(motivoAparelho||'sem voz masculina pt');
          return;
        }
        telemetria('antonio_servidor');
        /* v75: pre-busca do proximo ANTES de baixar o atual competia
           no espacamento de 0,9s do servidor e atrasava o 1o audio.
           Pipeline enche no onplaying, 1 a frente. */
        baixarTts(chaveCache)
      .then(function(b){
        var a=document.getElementById('vozPlayer')||new Audio();
        try{if(navigator.audioSession)navigator.audioSession.type='playback';}catch(e){} /* alto-falante sempre: play-and-record = fone de ouvido inaudivel */
        try{a.setAttribute('playsinline','');}catch(e){}
        instalarDonoUnicoVozPlayer();
        /* v66 RAIZ erro-no-audio (print Danilo 12:50, v65): o audio
           baixou e o player falhou UMA vez e ja virou erro na tela,
           sem retry, sem codigo do erro e sem guarda contra evento
           velho: onerror/onended/play-rejeitado de um src anterior
           (troca de pedaco, destrave removendo src) declarava falha
           da fala atual. Agora: handlers ANTES do src, token por
           tentativa (evento velho ignorado), retry interno blob URL
           -> data URL (WKWebView recusa blob as vezes), AbortError
           de troca de src nao e erro, e erro visivel so depois das
           duas tentativas, com o codigo exato do player. */
        var tocou=false, tentativaPlayer=0, urlAtual=null;
        function vigente(t){return t===tentativaPlayer&&!avancou&&minhaGeracao===geracaoTts;}
        function codigoErroPlayer(){
          try{var me=a.error;return 'codigo '+(me?me.code:'?')+
            ' rede '+a.networkState+' pronto '+a.readyState;}catch(e){return 'codigo ?';}}
        function falharPlayer(nome,detalhe){
          /* v75: falha do player nao para a leitura: apaga o cache
             deste pedaco, baixa de novo e toca de novo (ate 3
             rodadas); so depois guarda pendente. Parar aqui era o
             nao-termina-o-texto. */
          atual.__retryPlayer=(atual.__retryPlayer||0)+1;
          if(atual.__retryPlayer<=3&&minhaGeracao===geracaoTts&&!avancou){
            telemetria('tts_retry_player',String(atual.__retryPlayer));
            delete cacheTts[(atual.bravo?'B:':'N:')+chaveCache];
            setTimeout(function(){if(minhaGeracao===geracaoTts&&!avancou)tentarServidor();},800);
            return;}
          registrarErro('tocar no player',nome,detalhe,'guardar a fala pro proximo toque');
          falharDeVez('Nao consegui falar agora, Danilo: minha voz Antonio falhou no player do aparelho mesmo no retry. A resposta esta escrita aqui em cima e eu tento de novo no proximo toque.',{error:'tts'});}
        function tentarTocar(src,t){
          if(!vigente(t))return;
          comVozPlayerInterno(function(){
            a.onplaying=function(){if(!vigente(t))return;tocou=true;prebuscarProximo(1); /* v75 so 1 a frente: 2 competiam no espacamento e atrasavam o proximo */telemetria('tts_play_ok');
            /* v104 medida real no aparelho: fim da fala -> primeiro som */
            if(window.__zeusUltimaFalaTs){var msSom=Date.now()-window.__zeusUltimaFalaTs;window.__zeusUltimaFalaTs=0;telemetria('voz_primeiro_som_ms',String(msSom));}ultimoTtsTocouTs=Date.now();try{if(navigator.audioSession)navigator.audioSession.type='playback';}catch(e){} comVozPlayerInterno(function(){a.volume=1.0;a.muted=false;});avisarStart();};
            a.onended=function(){if(!vigente(t))return;if(urlAtual&&urlAtual.indexOf('blob:')===0)try{URL.revokeObjectURL(urlAtual);}catch(e){} if(atual.onend)atual.onend({});avancar();};
            a.onerror=function(){
              if(!vigente(t)||tocou)return; /* evento velho ou ja soou: nao e falha desta fala */
              telemetria('tts_player_erro',codigoErroPlayer());
              if(t===0){retryDataUrl();return;}
              falharPlayer('erro-no-audio','a voz Antonio falhou no player ('+codigoErroPlayer()+') mesmo no retry');};
            a.src=src; a.volume=1.0; a.muted=false;
            try{a.preservesPitch=true;a.webkitPreservesPitch=true;}catch(e){}
            a.playbackRate=atual.bravo?0.92:1.0; /* natural; bravo grave/lento */
            try{if(a.load)a.load();}catch(e){}
          });
          var p=comVozPlayerInterno(function(){return a.play();});
          if(p&&p.catch)p.catch(function(e){
            if(!vigente(t)||tocou)return;
            if(e&&e.name==='AbortError')return; /* troca de src/pausa: a fala nova manda */
            telemetria('tts_play_rejeitado',(e&&e.name)||'play');
            if(e&&e.name==='NotAllowedError'){
              playerDesbloqueado=false; /* proximo gesto no telefoninho destrava e a pendente sai */
              registrarErro('tocar no player','NotAllowedError','o iPhone barrou a voz Antonio fora do gesto de toque','guardar a fala pro proximo toque no telefoninho');
              falharDeVez('Nao consegui falar agora, Danilo: o aparelho barrou o audio. Aperta o telefoninho que eu tento de novo.',{error:'play'});return;}
            if(t===0){retryDataUrl();return;}
            falharPlayer((e&&e.name)||'play','a voz Antonio foi recusada pelo player mesmo no retry');});
          /* watchdog por tentativa: play de novo aos 2,6s; sem som
             aos 6s troca pra data URL; erro so apos a 2a tentativa */
          setTimeout(function(){
            if(!vigente(t)||tocou)return;
            if(a.currentTime>0&&!a.paused){tocou=true;return;}
            comVozPlayerInterno(function(){var p2=a.play();if(p2&&p2.catch)p2.catch(function(){});});
            setTimeout(function(){
              if(!vigente(t)||tocou)return;
              if(a.currentTime>0&&!a.paused){tocou=true;return;}
              if(t===0){retryDataUrl();return;}
              falharPlayer('audio-nao-comecou','a voz Antonio aceitou mas nenhum som saiu, nem no retry ('+codigoErroPlayer()+')');
            },3400);
          },2600);
        }
        function retryDataUrl(){
          tentativaPlayer=1; tocou=false;
          telemetria('tts_player_retry_dataurl');
          function viaBlob(){urlAtual=URL.createObjectURL(b);tentarTocar(urlAtual,1);}
          try{
            if(typeof FileReader==='undefined'){viaBlob();return;}
            var fr=new FileReader();
            fr.onload=function(){urlAtual=String(fr.result||'');tentarTocar(urlAtual,1);};
            fr.onerror=function(){viaBlob();};
            fr.readAsDataURL(b);
          }catch(e){viaBlob();}
        }
        /* v72: seguranca so avanca se NAO esta tocando; tocando,
           reagenda. O timer seco cortava pedaco no meio quando o
           comeco atrasava (retry/player) = nao lia a resposta toda. */
        (function segurancaFila(vezes){
          setTimeout(function(){
            if(avancou||minhaGeracao!==geracaoTts)return;
            if(tocou&&!a.ended&&!(a.duration&&a.currentTime>=a.duration-0.2)){
              /* v75: currentTime>0 avancava e cortava o pedaco no
                 meio se o onended atrasasse/pausasse. Tocando ou
                 pausado no meio: tenta play e reagenda, nunca corta. */
              if(a.paused)comVozPlayerInterno(function(){var pp=a.play();if(pp&&pp.catch)pp.catch(function(){});});
              segurancaFila(0);return;}
            if(tocou&&a.ended){avancar();return;}
            if((vezes||0)>=6){falharPlayer('travou','o audio nao comecou nem no watchdog');return;}
            segurancaFila((vezes||0)+1);
          },6000+String(atual.text||'').length*170);
        })(0);
        urlAtual=URL.createObjectURL(b);
        tentarTocar(urlAtual,0);
      })
      .catch(function(e){
        /* v72 pedaco repete: 2 rodadas extras espacadas (2s/4s)
           alem das 3 tentativas do baixarTtsGlobal; 403 nao repete.
           So depois disso e falha de vez, sem pular o pedaco. */
        atual.__retryPedaco=(atual.__retryPedaco||0)+1;
        if((!e||e.status!==403)&&atual.__retryPedaco<=(atual.__primeiro?2:8)&&minhaGeracao===geracaoTts){
          /* v75: insiste no MESMO pedaco ate tocar. v107: no PRIMEIRO
             pedaco a insistencia e curta (2 rodadas, espera <=1,8s):
             8 rodadas x retry do cliente x 3 tentativas do servidor
             era o silencio de quase 1min/>2min relatado. Falha do 1o
             som vira aviso honesto rapido; pedacos seguintes (com o
             anterior tocando) seguem insistindo 8x pra ler tudo. */
          telemetria('tts_retry_pedaco',String(atual.__retryPedaco));
          setTimeout(function(){if(minhaGeracao===geracaoTts&&!avancou)tentarServidor();},
            atual.__primeiro?Math.min(600*atual.__retryPedaco,1800):Math.min(1200*atual.__retryPedaco,6000));
          return;
        }
        telemetria('tts_falha',String((e&&e.status)||(e&&e.message)||'erro'));ultimoTts='';ultimoTtsTs=0;
        registrarErro('gerar audio no servidor',e&&e.status?('HTTP '+e.status):((e&&e.name)||'rede'),
          (e&&e.status===403?'a ligacao com o servidor venceu; voz do aparelho assume':'a voz Antonio nao entregou o audio nem no retry espacado'+(e&&e.detalhe?(' ('+e.detalhe+')'):'')),
          'guardar a fala pro proximo toque');
        if(e&&e.status===403){
          try{localStorage.removeItem('zeusAppToken');}catch(e){}
          var txt403=String(atual.text||''); /* v115 chunk, nao utterance inteira */
          var falou403=false;
          try{falou403=falarAparelho(txt403,!!atual.bravo,
            function(){if(atual.onend)atual.onend({});},
            function(){falharDeVez('A resposta esta escrita aqui em cima, Danilo.',{error:'tts',status:403});});}catch(e){}
          if(!falou403)falharDeVez('A resposta esta escrita aqui em cima, Danilo.',{error:'tts',status:403});
          return;}
        /* v67 sem retry de pedaco: baixarTtsGlobal ja tentou 3x
           espacado; reenfileirar em 350ms era a 3a camada de
           martelada que derrubava o servico gratis */
        falharDeVez('Nao consegui falar agora, Danilo: minha voz Antonio falhou no servidor mesmo no retry. A resposta esta escrita aqui em cima e eu tento de novo no proximo toque.',{error:'tts',status:e&&e.status});});
      }
      var falouPrimeiro=tentarAparelhoPrimeiro();
      if(!falouPrimeiro)tentarServidor();
    })();
  }
  /* v27 UMA VOZ SO: clipe gravado da previa (assets/voz-*.mp3, nem
     existe no Pages) nunca toca no vozPlayer; quem fala e so o TTS
     grave do servidor. Vigia leve 200ms, sem MutationObserver. */
  seguro('barrar-clipes-previa',function(){
    setInterval(function(){
      var a=document.getElementById('vozPlayer');
      if(a&&a.src&&a.src.indexOf('assets/voz-')>=0){
        try{a.pause();a.removeAttribute('src');a.load();
          /* v29: sem 'ended' a cadeia de clipes da previa ficava presa
             esperando e a resposta final da busca nunca era falada */
          a.dispatchEvent(new Event('ended'));}catch(e){}
      }
    },200);
  });
  var speakOrig=null;
  var ultimoCancelSynth=0;
  function falarAparelho(texto,bravo,aoTerminar,aoFalhar,qualquerPt){
    /* v64 deviceSpeak da previa LITERAL na deteccao: onstart OU poll
       synth.speaking a cada 180ms, resume se paused, nao comecou em
       2,4s = cancel + retry 1x apos 180ms, espera 90ms apos cancel.
       A v63 divergiu: so onstart em 1,8s e cancelava fala boa se o
       WKWebView nao disparasse onstart. Sem homem pt real (campo
       v40/v58: getVoices vazio/so Luciana no aparelho dele) retorna
       false rapido e a voz Antonio fala; feminina jamais. */
    var chamou=false;
    function terminar(){if(!chamou){chamou=true;fallbackAudivel=false;if(aoTerminar)aoTerminar();}}
    function falhar(motivo){if(!chamou){chamou=true;fallbackAudivel=false;
      motivoAparelho=motivo||'a voz do aparelho nao comecou a falar';
      telemetria('voz_previa_nao_comecou');
      registrarErro('voz do aparelho','synth-nao-comecou',motivoAparelho,'a voz Antonio no servidor',false);
      if(aoFalhar)aoFalhar();else if(aoTerminar)aoTerminar();}}
    try{
      if(!speakOrig||!window.SpeechSynthesisUtterance)return false;
      try{if(navigator.audioSession)navigator.audioSession.type='playback';}catch(e){}
      var masc=pickVoicePrevia();
      /* v115: qualquerPt NAO pega a primeira pt (era a Luciana,
         feminina, chamada de "voz masculina" no print 21:25).
         Reserva do aparelho so com voz masculina pt real; sem ela,
         retorna false honesto e o Antonio do servidor assume. */
      if(!masc){
        resumirVozesPt();
        motivoAparelho='sem voz masculina pt no aparelho (entregou: '+vozesPtReais+')';
        telemetria('previa_sem_masculina',vozesPtReais.slice(0,80));
        registrarErro('voz do aparelho','sem-voz-masculina-pt',motivoAparelho,'a voz Antonio no servidor',false);
        if(listaVozesVazia&&!jaEsperouVozes){
          /* lista vazia pode ser carga atrasada do iPhone: espera
             voiceschanged ate 1,5s UMA vez, sem atropelar o handler
             da previa; lista com vozes e sem homem nao espera nada,
             vai direto pra voz Antonio em toda fala. */
          jaEsperouVozes=true; semHomemConhecido=true;
          var tentou=false, handlerAntes=null;
          try{handlerAntes=window.speechSynthesis.onvoiceschanged;}catch(e){}
          var retry=function(){if(tentou)return;tentou=true;
            try{window.speechSynthesis.onvoiceschanged=handlerAntes;}catch(e){}
            if(!falarAparelho(texto,bravo,aoTerminar,aoFalhar,qualquerPt))falhar(motivoAparelho);};
          try{window.speechSynthesis.onvoiceschanged=function(ev){
            if(handlerAntes)try{handlerAntes(ev);}catch(e){} retry();};}catch(e){}
          setTimeout(retry,1500); return true;}
        semHomemConhecido=true;
        return false;}
      semHomemConhecido=false; motivoAparelho='';
      telemetria('voz_previa_aparelho',masc.name+'/'+masc.lang);
      var started=false, caiu=false, retentou=false, ignorarEnd=false;
      function comecar(){
        if(chamou||caiu)return; ignorarEnd=false;
        try{if(navigator.audioSession)navigator.audioSession.type='playback';}catch(e){}
        var u=new SpeechSynthesisUtterance(falaFluidaPrevia(String(texto||'')));
        u.lang='pt-BR'; u.volume=1.0; /* Iris v134: teto da API speechSynthesis, sem clipping */ u.rate=ritmoAtualPrevia(bravo); u.pitch=pitchAtualPrevia(bravo);
        u.voice=masc;
        u.onstart=function(){started=true;fallbackAudivel=true;ultimoTtsTocouTs=Date.now();};
        u.onend=function(){if(!ignorarEnd)terminar();};
        u.onerror=function(){if(!started)falhou();else terminar();};
        (window.__zeusFixSpeakOrig||speakOrig)(u);
        try{if(window.speechSynthesis.resume)window.speechSynthesis.resume();}catch(e){}
        var t0=Date.now();
        (function poll(){
          if(chamou||caiu)return;
          var synth=window.speechSynthesis;
          if(synth.paused)try{synth.resume();}catch(e){}
          if(synth.speaking&&!started){started=true;fallbackAudivel=true;ultimoTtsTocouTs=Date.now();}
          var elapsed=Date.now()-t0;
          if(!started&&elapsed>2400){falhou();return;}
          if(started&&!synth.speaking&&!synth.pending&&elapsed>800){terminar();return;}
          setTimeout(poll,180);
        })();
      }
      function falhou(){
        if(caiu||chamou)return; ignorarEnd=true;
        seguro('fallback-mudo-cancel',function(){window.__zeusFixPermitirCancel=true;
          try{window.speechSynthesis.cancel();}finally{window.__zeusFixPermitirCancel=false;}});
        ultimoCancelSynth=Date.now();
        if(started){caiu=true;terminar();return;}
        if(!retentou){retentou=true;
          setTimeout(comecar,180); return;}
        caiu=true;
        falhar('a voz do aparelho ('+masc.name+') aceitou e nao comecou a falar em 2,4s, nem no retry');
      }
      var espera=Math.max(0,90-(Date.now()-ultimoCancelSynth));
      if(espera)setTimeout(comecar,espera); else comecar();
      setTimeout(terminar,6000+String(texto||'').length*140);
      return true;
    }catch(e){return false;}
  }
  window.__zeusFixFalarAparelho=falarAparelho;
  seguro('vozes-preload',function(){if(window.speechSynthesis){
    /* v58 RAIZ mudo 2: pickVoice/pickVoiceAnyPt da previa retornam
       null sem voz masculina pt na lista (WKWebView getVoices vazio/
       so Luciana) e deviceSpeak cai em reserva() = clipe barrado =
       finish mudo. Lista ganha um Felipe pt-BR sintetico: quem fala
       de verdade e o TTS Donato (speak interceptado ignora u.voice);
       falarAparelho exclui o fake, feminina nunca entra. */
    var getVoicesOrig=window.speechSynthesis.getVoices.bind(window.speechSynthesis);
    window.speechSynthesis.getVoices=function(){
      var vs=[]; try{vs=getVoicesOrig()||[];}catch(e){}
      if(!vs.some(function(v){return /^pt/i.test(v.lang||'')&&/felipe|ricardo|jorge/i.test(v.name||'');}))
        vs=vs.concat([{name:'Felipe',lang:'pt-BR',localService:true,default:false,voiceURI:'zeus-voz-previa',__zeusFake:true}]);
      return vs;};
    window.speechSynthesis.getVoices();
    /* v64 aquece a lista ja no boot e registra o que o aparelho tem;
       voiceschanged encadeado, sem apagar o handler da previa */
    seguro('vozes-boot',function(){resumirVozesPt();
      var antes=window.speechSynthesis.onvoiceschanged;
      window.speechSynthesis.onvoiceschanged=function(ev){
        if(antes)try{antes(ev);}catch(e){}
        resumirVozesPt();
        if(pickVoicePrevia())semHomemConhecido=false;};});
    }});
  seguro('voz-unica',function(){
    if(!('speechSynthesis' in window))return;
    speakOrig=window.speechSynthesis.speak.bind(window.speechSynthesis);
    window.__zeusFixSpeakOrig=speakOrig;
    var cancelOrig=window.speechSynthesis.cancel.bind(window.speechSynthesis);
    window.speechSynthesis.cancel=function(){
      /* v52 RAIZ mudo: cancel da previa/watchdog matava TTS baixando
         E a utterance masculina do fallback (cancelOrig). So
         calarTudo() (barge-in/toque) pode cancelar de verdade. */
      if(window.__zeusFixPermitirCancel){try{cancelOrig();}catch(e){}}
    };
    window.speechSynthesis.speak=function(u){
      if(!audioLiberado){guardarFalaPendente(String(u.text||'')); avisarFalhaVoz('Minha voz esta barrada ate voce tocar no telefoninho, Danilo. Toquei, eu falo.'); /* v52 sem silencio sem aviso */
        setTimeout(function(){try{if(u.onerror)u.onerror({error:'audio-barrado-ate-telefoninho'});}catch(e){}},30);return;}
      if(Date.now()<(window.__zeusSpotifySilencioAte||0)){setTimeout(function(){try{if(u.onend)u.onend({});}catch(e){}},30);return;}
      /* v63 aparelho primeiro, pareado ou nao: a voz da previa e
         gratuita e nao depende do servidor. Pareamento so entra se
         a voz Antonio for necessaria (tentarServidor). */
      try{u.volume=1.0;}catch(e){} /* Iris v134: nenhuma fala entra abaixo do teto */
      tocarTts(u);
    };
  });
  function calarTudo(){
    /* v31 barge-in imediato: sem isto tocandoTts ficava true ate o
       timeout da fila (4s+) e o interim seguia bloqueado apos calar */
    /* v62: calou antes de qualquer som sair = a fala nao aconteceu;
       desmarca dedupe/vigia pra resposta nao morrer escrita calada */
    if((tocandoTts||filaTts.length)&&ultimoTtsTocouTs<ultimoTtsTs&&!falandoAudivel()){
      telemetria('calar_antes_do_som');
      ultimoTts='';ultimoTtsTs=0;
      if(vigiaGlobalTxt&&(vigiaGlobalTxt===falaAceitaTexto||falaAceitaTexto.indexOf(vigiaGlobalTxt.slice(0,40))>=0))
        vigiaGlobalTxt='';
    }
    geracaoTts++; filaTts=[]; tocandoTts=false; textoFalando=''; fallbackAudivel=false;
    seguro('calar',function(){window.__zeusFixPermitirCancel=true;try{if(window.speechSynthesis)window.speechSynthesis.cancel();}finally{window.__zeusFixPermitirCancel=false;}});
    seguro('calar-audio',function(){
      var a=document.getElementById('vozPlayer');
      /* v53: calar nao pode desfazer o destrave em curso (src silencio) */
      if(a&&!(desbloqueandoPlayer&&String(a.src||a.currentSrc||'').indexOf('data:audio')===0)){comVozPlayerInterno(function(){a.pause();try{a.removeAttribute('src');a.load();}catch(e){}});}});
  }
  /* v31 eco x Danilo: se quase toda palavra ouvida esta no texto que
     o Zeus esta falando, e o eco dele; palavra nova = Danilo por cima */
  function ehEco(texto){
    var ref=semAcento((textoFalando+' '+ultimoTts));
    if(!ref.trim())return false;
    if(/^\s*(para|espera|calma|silencio|chega|ouve|escuta)\b/.test(semAcento(texto)))return false; /* v31 comando de parar cala sempre */
    var palavras=semAcento(texto).replace(/[^a-z0-9 ]/g,' ').split(/\s+/).filter(function(w){return w.length>2;});
    if(!palavras.length)return true;
    var dentro=palavras.filter(function(w){return ref.indexOf(w)>=0;}).length;
    return dentro/palavras.length>=0.6;
  }
  window.__zeusFixCalarTudo=calarTudo;
  window.__zeusFixEhEco=ehEco;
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

  /* Spotify real via servidor pareado + calculadora cientifica.
     Roteia ANTES da previa (que tocava demo iTunes): artista/CD,
     musica, curtidas, playlist, pausar/pular/voltar e volume da
     conta/Alexa. Volume sem dizer "sua voz" e do Spotify. */
  function semAcento(t){return String(t||'').toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g,'');}

  /* v62 sugestao Claudio (Danilo 20/12 11:40), so o util provavel:
     normalizacao pt-BR (hesitacao/abreviacao/repeticao), correcao
     por distancia de edicao + chave fonetica contra vocabulario do
     dominio, confianca com pergunta curta especifica em ambiguidade
     ou acao destrutiva, e aprendizado local de "nao, eu disse X".
     Fora, sem fingir: RNNoise/DeepFilterNet/Silero WASM, AudioWorklet
     novo e STT pago/n-best nao estao ligados neste app. */
  var VOCAB_DOMINIO={danilo:['danilu','danillo'],elaine:['elayne','helaine'],
    toqi:['toqui','toquei'],hermes:['ermes','hermis'],demeter:['demete','demetria'],
    orfeu:['orfeo','orfe'],iris:['iriz'],slack:['slaque','slacke','slec','islaque','eslaque','snapchat'],
    spotify:['spotfy','espotifai','spotifai','spotifi'],ipatinga:['patinga','ipatinga'],
    zeus:['zeuz'],claudio:['claudinho'],muse:['muzi','miuse'],tiktok:['tiquetogue','tictoc']};
  var PALAVRAS_COMUNS={manda:1,mandar:1,mensagem:1,equipe:1,canal:1,grupo:1,tempo:1,clima:1,volume:1,musica:1,toca:1,pula:1,hoje:1,amanha:1,ontem:1,cheguei:1,erro:1,voz:1,fala:1,quero:1,pode:1,isso:1,aquilo:1,ele:1,ela:1,eles:1};
  function chaveFonetica(w){
    return semAcento(w).replace(/ph/g,'f').replace(/y/g,'i').replace(/k/g,'c')
      .replace(/ch/g,'x').replace(/lh/g,'li').replace(/nh/g,'ni')
      .replace(/ss/g,'s').replace(/c(?=[ei])/g,'s').replace(/g(?=[ei])/g,'j')
      .replace(/^h/,'').replace(/([aeiou])\1+/g,'$1').replace(/m$/,'n');
  }
  function distanciaEdicao(a,b){
    var m=a.length,n=b.length,d=[],i,j;
    for(i=0;i<=m;i++){d[i]=[i];}
    for(j=0;j<=n;j++){d[0][j]=j;}
    for(i=1;i<=m;i++)for(j=1;j<=n;j++){
      var custo=a[i-1]===b[j-1]?0:1;
      d[i][j]=Math.min(d[i-1][j]+1,d[i][j-1]+1,d[i-1][j-1]+custo);
      if(i>1&&j>1&&a[i-1]===b[j-2]&&a[i-2]===b[j-1])
        d[i][j]=Math.min(d[i][j],d[i-2][j-2]+1); /* Damerau: transposicao */
    }
    return d[m][n];
  }
  function vocabPessoal(){
    try{var v=JSON.parse(localStorage.getItem('zeusVocabPessoal')||'[]');
      return Array.isArray(v)?v:[];}catch(e){return [];}
  }
  function corrigirToken(w,correcoes){
    if(w.length<4||PALAVRAS_COMUNS[w])return w;
    var pessoal=vocabPessoal();
    for(var i=0;i<pessoal.length;i++)
      if(pessoal[i]&&pessoal[i].de===w){correcoes.push({de:w,para:pessoal[i].para,confianca:0.99});return pessoal[i].para;}
    var melhor=null,melhorDist=99,segundo=99;
    Object.keys(VOCAB_DOMINIO).forEach(function(canon){
      if(w===canon){melhor=canon;melhorDist=0;return;}
      if(VOCAB_DOMINIO[canon].indexOf(w)>=0){melhor=canon;melhorDist=0;segundo=99;return;}
      var dist=distanciaEdicao(w,canon);
      if(chaveFonetica(w)===chaveFonetica(canon))dist=Math.min(dist,1);
      if(dist<melhorDist){segundo=melhorDist;melhorDist=dist;melhor=canon;}
      else if(dist<segundo)segundo=dist;
    });
    var limite=w.length>=8?2:1;
    /* baixa confianca/empate: nao corrige em silencio (Claudio) */
    if(melhor&&melhor!==w&&melhorDist<=limite&&segundo>melhorDist){
      correcoes.push({de:w,para:melhor,confianca:melhorDist===0?0.95:(melhorDist===1?0.85:0.7)});
      return melhor;
    }
    return w;
  }
  function normalizarEntrada(texto){
    var original=String(texto||'');
    var t=' '+semAcento(original)+' ';
    t=t.replace(/\b(e{3,}|eh+|ahn+|hum+|tipo assim|tipo)\b/g,' ')
       .replace(/\bvc\b/g,'voce').replace(/\btbm?\b/g,'tambem')
       .replace(/\bpq\b/g,'porque').replace(/\bblz\b/g,'beleza')
       .replace(/\bmsg\b/g,'mensagem').replace(/\bhj\b/g,'hoje')
       .replace(/\bq\b/g,'que').replace(/[^a-z0-9% ]/g,' ')
       .replace(/\s+/g,' ').trim();
    var correcoes=[],palavras=t?t.split(' '):[],out=[];
    palavras.forEach(function(w){
      var c=corrigirToken(w,correcoes);
      if(out[out.length-1]!==c)out.push(c); /* repeticao de hesitacao */
    });
    var conf=correcoes.length?Math.min.apply(null,correcoes.map(function(c){return c.confianca;})):0.95;
    return {original:original,texto:out.join(' '),correcoes:correcoes,confianca:conf};
  }
  window.__zeusFixNormalizarEntrada=normalizarEntrada;
  function aprenderCorrecao(texto){
    if(typeof ehCodigo==='function'&&ehCodigo(texto))return null; /* v136 codigo vence aprendizado */
    /* correcao de dia/valor em conversa vai pro servidor com contexto,
       nao vira vocabulario solto ("Aprendi: quinta" v186) */
    if(/\b(segunda|terca|quarta|quinta|sexta|sabado|domingo)\b/i.test(semAcento(texto)))return null;
    if(String(texto||'').trim().split(/\s+/).length>6)return null;
    var m=String(texto||'').match(/\bn[aã]o[, ]+(?:eu disse|é|e|era)\s+([a-zA-ZÀ-ÿ][\wÀ-ÿ-]*)/i)
      ||String(texto||'').match(/\bcorrige[: ]+([a-zA-ZÀ-ÿ][\wÀ-ÿ-]*)/i);
    if(!m||PALAVRAS_COMUNS[semAcento(m[1])])return null;
    var para=semAcento(m[1]),lista=vocabPessoal();
    lista=lista.filter(function(x){return x.para!==para;});
    lista.push({para:para,ts:Date.now()});
    try{localStorage.setItem('zeusVocabPessoal',JSON.stringify(lista.slice(-50)));}catch(e){}
    return para;
  }
  window.__zeusFixAprenderCorrecao=aprenderCorrecao;

  /* Atlas v135: codigo vence clarificacao/calc/clima/busca/aprendizado
     no cliente tambem (servidor roda sandbox). Espelho intencao_codigo. */
  function ehCodigo(t){var n=semAcento(t); /* v141 corrigir/refatorar/testar + parafrases 37-49 */
    if(/\b(nao|nunca|sem)\s+(cria|crie|implementa|faz|escreve|roda|executa|corrige|refatora)\b/.test(n))return false; /* v141 nao colado no verbo */
    return /\b(cria|crie|implementa|faz um|faca|escreve|monta|gera um|corrige|corrigir|refatora|refatorar|reescreve|melhora|reproduz|pega|testes automatizados|tratador de erros|sistema de registro|separa|separando|registra|sistema de log|quero|tentar de novo|tenta de novo|backoff|mistura|soma reais)\b/.test(n)
      &&/\b(script|programa|funcao|pagininha|pagina html|codigo|calculadora|conversor|verificador|encurtador|agenda simples|jogo de adivinhar|loop|arquivo|desconto|media|data invalida|fila|e-mail|email|registro de erros|numeros magicos|chamada de internet|real e dolar|moeda|dolar|erro|erros|log|tentativa|tentativas|requisicao|brl|usd|lista gigante|apaga|temporario|prioridade|teclado)\b/.test(n)
      &&/\b(roda|testa|executa|mostra|confere|gera tres|prova|mede|simula|lista antes|le o arquivo de volta|le de volta|mostrando|registro de cada|termina|ordem de execucao|intactos|resultado final)\b/.test(n);}
  window.__zeusFixEhCodigo=ehCodigo;
  function analisarIntencao(texto){
    var norm=normalizarEntrada(texto),n=norm.texto;
    var base=intencaoSentido(n);
    /* pagar conta/valor nunca e apagar; so apagar e destrutivo. */
    var pagarFinanceiro=/\b(paga|pagar|pagando|paguei)\b/.test(n)
      &&/\b(conta|boleto|pix|alianca|aliancas|cartao|fatura|aluguel|parcela|divida|valor|reais|\d)\b/.test(n);
    var destrutiva=!pagarFinanceiro
      &&/\b(apaga|apagar|deleta|deletar|exclui|excluir|transfere|transferir)\b/.test(n);
    /* v125: pergunta/pesquisa informativa nunca vira clarificacao
       apagar/pagar no cliente (Pix encostando ele pra pagar). */
    var informativa=n.split(' ').length>=5&&(/\b(pix|farmacia|drogaria|limite|roubarem|roubado|madrugada|plantao)\b/.test(n)||/\b(qual|onde|como|quando|porque|por que)\b/.test(n));
    if(informativa||ehCodigo(texto))destrutiva=false;
    var ambiguoPronome=/\b(isso|aquilo|ele|ela|eles|elas)\b/.test(n)
      &&!/\b(slack|muse|equipe|canal|grupo|spotify|ipatinga)\b/.test(n);
    var mandaSemDestino=/\b(manda|mandar|mande|envia|enviar|avisa|avisar|avise)\b/.test(n)&&ambiguoPronome;
    var pergunta='',ambTipo='';
    var ctxAmb=(Date.now()-ultimoTopicoTs<180000)?ultimoTopico:'';
    if(/\b(curtidas?|likes?)\b/.test(n)&&!/\b(tiktok|tik tok|video|post|postagem|spotify|musicas?|toca|tocar|coloca|bota|poe|ouvir|escutar)\b/.test(n)&&ctxAmb!=='tiktok'&&ctxAmb!=='musica'){
      ambTipo='curtidas';pergunta='Curtidas de onde, Danilo: 1) do teu vídeo no TikTok ou 2) tuas músicas curtidas no Spotify?';
    }else if(/\bseguidores\b/.test(n)&&!/\b(tiktok|tik tok|instagram|insta)\b/.test(n)){
      ambTipo='seguidores';pergunta='Seguidores de onde, Danilo: 1) TikTok ou 2) Instagram?';
    }else if(/\b(volume|som)\b/.test(n)&&/\b(aumenta|aumentar|sobe|subir|baixa|baixar|diminui|diminuir)\b/.test(n)&&!/\b(spotify|musica|sua voz|tua voz|voz)\b/.test(n)&&ctxAmb!=='musica'&&ctxAmb!=='voz'){
      ambTipo='volume';pergunta='Volume de quem, Danilo: 1) da minha voz ou 2) do Spotify?';
    }else if(/^\s*(zeus[, ]*)?(pausa|para|continua)( isso| ai| essa)?\s*$/.test(n)&&ctxAmb!=='musica'){
      ambTipo='pausa';pergunta='Pausar o quê, Danilo: 1) a música no Spotify ou 2) um vídeo?';
    }
    if(pergunta){}
    else if(destrutiva&&ambiguoPronome)
      pergunta='Entendi que e pra apagar, mas nao o que. E 1) a ultima coisa da conversa ou 2) outra coisa que voce vai me dizer o nome? Nao apago nada ate voce confirmar.';
    else if(mandaSemDestino)
      pergunta='Entendi o recado, faltou o destino. E 1) mando no Slack pra equipe ou 2) deixo anotado aqui na conversa?';
    var conf=base.tipo==='conversa'?0.55:(base.pontos>=6?0.95:base.pontos>=5?0.9:0.8);
    conf=Math.min(conf,norm.confianca);
    return {intent:pergunta?'clarificacao':base.tipo,
      entities:{ambiguidade:ambTipo,original:texto,destino:/\bslack\b/.test(n)?'slack':(/\bmuse|equipe\b/.test(n)?'equipe':null),
        mensagem:extrairMensagemSlack(texto)},
      confidence:pergunta?0.45:conf,needs_clarification:!!pergunta,
      clarification_question:pergunta,normalized_text:n,correcoes:norm.correcoes,
      destrutiva:destrutiva};
  }
  window.__zeusFixAnalisarIntencao=analisarIntencao;
  function ehSpotify(t){
    var n=semAcento(t);
    if(/sua voz|volume da (sua )?voz/.test(n))return false;
    if(/tiktok|tik tok|\bvideo\b/.test(n))return false; /* v79 curtidas do video TikTok nao e Spotify */
    if(/\b(quantas?|quantos?)\b.*\b(curtidas?|likes?)\b/.test(n))return false; /* v82 pergunta de curtida nao toca nada */
    /* pula so e Spotify com objeto musical: pular deposito nao pula faixa */
    return /spotify|playlist|pasta de musica|toca\s|bota\s|coloca\s|poe\s|solta o som|quero (ouvir|escutar)|passa essa|volta uma|para a musica|pausa a musica|continua a musica|pula (essa|a musica|a faixa|pra proxima)|proxima musica|troca a musica|musica anterior|volta a musica/.test(n)
      ||(/\bcurtidas?\b/.test(n)&&/\b(toca|tocar|coloca|bota|poe|ouvir|escutar|musicas?)\b/.test(n))
      ||(/\bvolume\b/.test(n)&&/\b(spotify|musica)\b/.test(n))||/^(zeus[, ]*)?(coloca|poe|bota|toca)\s+(as\s+|os\s+)?melhores\b/.test(n); /* v52 coloca as melhores Zeze... = playlist artista */
  }
  window.__zeusFixEhSpotify=ehSpotify;
  var spotifySilencioAte=0;
  function falarJarvis(texto,bravo,aoFalhar){
    if(Date.now()<spotifySilencioAte){if(aoFalhar)aoFalhar();return;}
    seguro('falar-jarvis',function(){
      if(texto&&'speechSynthesis' in window&&window.SpeechSynthesisUtterance){
        var u=new SpeechSynthesisUtterance(texto); u.volume=1.0; u.bravo=!!bravo; /* Iris v134 volume maximo */
        if(aoFalhar){u.__zeusVigia=true;var chamou=false;u.onerror=function(){if(!chamou){chamou=true;aoFalhar();}};}
        window.speechSynthesis.speak(u);}
      else if(aoFalhar)aoFalhar();
    });
  }
  window.__zeusFixFalar=falarJarvis;
  /* v36 RAIZ mudo (Danilo 19/12 11:36): vigia antiga so armava dentro
     de rotear() (mic/nativo). Resposta digitada ou da previa aparecia
     escrita e NUNCA falava. Vigia GLOBAL permanente: toda bolha final
     nova/trocada do Zeus e falada 1x, limpa pensando, qualquer caminho. */
  var vigiaGlobalTxt='', vigiaGlobalInit=false, vigiaFalhas=0, vigiaUltimoVisto='';
  seguro('vigia-global-fala',function(){
    setInterval(function(){
      seguro('vigia-global-tick',function(){
        /* v62 status preso em "toca no telefoninho pra eu falar"
           depois do toque/fala: destrava a tela, fala segue pela fila */
        if(audioLiberado){
          var stEl=document.getElementById('statusText');
          if(stEl&&/toca no telefoninho pra eu falar/i.test(stEl.textContent||'')){
            stEl.textContent='te esperando';
            var phEl=document.getElementById('phone');
            if(phEl&&phEl.classList&&phEl.classList.remove)phEl.classList.remove('need-tap');
          }
        }
        var chat=document.getElementById('chat'); if(!chat||!chat.querySelectorAll)return;
        var msgs=chat.querySelectorAll('.msg.zeus'); if(!msgs.length)return;
        var txt=String(msgs[msgs.length-1].textContent||'').trim();
        if(!vigiaGlobalInit){vigiaGlobalInit=true;vigiaGlobalTxt=txt;return;} /* nao le historico ao abrir */
        if(!txt||txt===vigiaGlobalTxt)return;
        if(/^um instante/i.test(txt))return; /* espera final, sem marcar */
        if(/^Nao consegui falar agora|^Minha voz caiu|^Erro na etapa/.test(txt)){vigiaGlobalTxt=txt;return;} /* v50/v62 aviso de falha nao vira loop de fala */
        if(txt!==vigiaUltimoVisto){vigiaUltimoVisto=txt;vigiaFalhas=0;}
        vigiaGlobalTxt=txt; limparPensando();
        if(Date.now()>spotifySilencioAte&&!/spotify/i.test(txt.slice(0,40))){
          /* v38: falha de fala NAO marca como falada pra sempre:
             desmarca e tenta de novo (ate 3x, 2,5s entre elas) */
          falarJarvis(txt,false,function(){
            if(vigiaFalhas<3){vigiaFalhas++;
              setTimeout(function(){if(vigiaGlobalTxt===txt)vigiaGlobalTxt='';},2500);}
          });
        }
      });
    },300);
  });
  window.__zeusFixVigiaGlobal=function(){return vigiaGlobalTxt;};
  function comandoSpotify(texto){
    /* Iris conversa17 (v200 igual): atalho /comando antes do
       servidor furava serializacao, historico e pendente do dono:
       fila executava fora da sequencia, lista respondia antes sem
       ver fila/TV e o pedido nao entrava no historico. TODO
       Spotify (botoes, clarificacao, comando) vai por rotear() ->
       /conversa-direta, dono unico no servidor. */
    rotear(String(texto||'').trim()); return;
    var t=String(texto||'').trim(), n=semAcento(t);
    if(/tiktok|tik tok|\bvideo\b/.test(n))return; /* v81 curtidas TikTok nunca Spotify, qualquer caminho */
    if(/volume/.test(n)&&!/spotify/.test(n))t=t+' do Spotify';
    if(/^curtidas?\b/.test(n))t='toca minhas curtidas no Spotify';
    if(/^playlist\b/.test(n))t='toca a '+t+' no Spotify';
    if(!/spotify/.test(semAcento(t)))t=t+' no Spotify';
    spotifySilencioAte=Date.now()+3000;window.__zeusSpotifySilencioAte=spotifySilencioAte; calarTudo(); status('te esperando'); mostrarCaixaSpotify('Spotify','Comandando…');
    var enviar=function(){
      return fetch(url()+'/comando',{method:'POST',
        headers:{'Content-Type':'application/json','X-Zeus-Token':token()},
        body:JSON.stringify({texto:t})})
        .then(function(r){return r.ok?r.json():null;}).catch(function(){return null;});
    };
    var promessa=pareado()?enviar():pedirPareamento().then(function(ok){return ok?enviar():null;});
    promessa.then(function(r){
      var resp=(r&&r.resposta)||'Spotify nao respondeu agora, Danilo. Confere se ele ta aberto na conta e pede de novo.';
      var capa=(r&&(r.capa||r.imagem))||((resp.match(/https?:\/\/\S+\.(?:jpg|jpeg|png|webp)\S*/i)||[])[0]||'');
      var volResp=resp.match(/volume[^0-9]{0,12}(\d{1,3})\s*%/i);
      if(volResp)spVolumeBox=Math.max(0,Math.min(100,parseInt(volResp[1],10)));
      mostrarCaixaSpotify('Spotify',resp.replace(/https?:\/\/\S+/g,'').slice(0,60),capa);
      bolha('zeus',resp); status('te esperando');
      /* v115 plano composto: confirma falando o plano curto (ordem
         Danilo 21:26). So quando o servidor marca falar=true;
         comando comum segue sem TTS pra nao pausar a musica. */
      if(r&&r.falar){spotifySilencioAte=0;window.__zeusSpotifySilencioAte=0;
        vigiaGlobalTxt=resp; falarJarvis(resp);}
    });
  }
  window.__zeusFixSpotify=comandoSpotify;

  /* Calculadora cientifica interna, inclusive numero por extenso
     composto ("cento e vinte e tres mais quarenta e cinco",
     "raiz quadrada de cento e quarenta e quatro",
     "quinze por cento de duzentos"). Parser proprio, sem eval. */
  var NUM_EXT={zero:0,um:1,uma:1,dois:2,duas:2,tres:3,quatro:4,cinco:5,seis:6,sete:7,oito:8,nove:9,dez:10,onze:11,doze:12,treze:13,catorze:14,quatorze:14,quinze:15,dezesseis:16,dezessete:17,dezoito:18,dezenove:19,vinte:20,trinta:30,quarenta:40,cinquenta:50,sessenta:60,setenta:70,oitenta:80,noventa:90,cem:100,cento:100,duzentos:200,duzentas:200,trezentos:300,trezentas:300,quatrocentos:400,quatrocentas:400,quinhentos:500,quinhentas:500,seiscentos:600,seiscentas:600,setecentos:700,setecentas:700,oitocentos:800,oitocentas:800,novecentos:900,novecentas:900};
  function numerosPorExtenso(t){
    var palavras=t.split(/\s+/), out=[], i=0;
    while(i<palavras.length){
      var w=palavras[i];
      if(!(w in NUM_EXT)&&w!=='mil'){out.push(w);i++;continue;}
      var total=0, atual=0, consumiu=false;
      while(i<palavras.length){
        var p=palavras[i];
        if(p==='e'&&consumiu&&i+1<palavras.length&&((palavras[i+1] in NUM_EXT)||palavras[i+1]==='mil')){i++;continue;}
        if(p==='mil'){atual=(atual||1)*1000;total+=atual;atual=0;consumiu=true;i++;continue;}
        if(p in NUM_EXT){atual+=NUM_EXT[p];consumiu=true;i++;continue;}
        break;
      }
      out.push(String(total+atual));
    }
    return out.join(' ');
  }
  /* Calculadora SO em pedido de conta explicito (30/12 noite, 19/58):
     pergunta conceitual com numero/%/3-2-1 no meio NUNCA vira conta.
     O gate antigo aceitava qualquer % ou operador na frase: "70% de
     chance de chuva significa chover 70% do dia?" virava 70% de 70%
     = 0,49 aqui no cliente, antes do servidor conceitual responder;
     "o que e backup 3-2-1?" virava 3-2-1 = 0. Conta explicita =
     verbo de conta, funcao matematica nomeada, ou a frase inteira e
     a expressao (digitos/operadores ou numero por extenso). */
  function ehContaExplicita(raw){
    if(ehCodigo(raw))return false;
    var n=semAcento(raw).replace(/\?+$/,'').trim()
      .replace(/^(zeus[, ]+|pra mim[, ]+|me (diz|diga|fala|fale)[, ]+)/,'');
    if(!n)return false;
    var funcao=/\b(raiz( quadrada)?|elevado a|potencia de|fatorial|seno|cosseno|tangente|logaritmo)\b/.test(n);
    var verbo=/^(calcula|calcule|calcular|conta|faz a conta|faca a conta|resolve|resolva|resultado de|quanto (e|da|fica|seria))\b/.test(n)
      ||/\b(calcula|calcule) (ai|pra mim|isso)\b/.test(n);
    if(verbo||funcao)return true;
    /* conceitual: pergunta sobre significado/conceito/seguranca com
       numero dentro nao e conta, mesmo com % ou hifen entre numeros */
    if(/\b(significa|quer dizer|o que e|o que sao|por que|porque|como funciona|pra que serve|para que serve|posso|pode|devo|protege|backup|chance|probabilidade|previsao|chuva|chover|remedio|alcool|dormir|colchao|cartao|salario|inflacao|apneia|gripe|antibiotico|diferenca entre|quais sao|quais sinais)\b/.test(n))
      return false;
    /* frase inteira = expressao: so digitos, operadores, % de, parenteses */
    if(/^[\d\s.,+\-*/x^÷()%]+(de\s+[\d\s.,]+)?$/.test(n)&&/\d/.test(n)
       &&/[-+*/x^÷%]/.test(n))return true;
    /* numero por extenso: a frase inteira e a conta falada */
    var palavrasConta=/^(um|uma|dois|duas|tres|quatro|cinco|seis|sete|oito|nove|dez|onze|doze|treze|catorze|quatorze|quinze|dezesseis|dezessete|dezoito|dezenove|vinte|trinta|quarenta|cinquenta|sessenta|setenta|oitenta|noventa|cem|cento|duzentos|duzentas|trezentos|trezentas|quatrocentos|quatrocentas|quinhentos|quinhentas|seiscentos|seiscentas|setecentos|setecentas|oitocentos|oitocentas|novecentos|novecentas|mil|e|mais|menos|vezes|dividido|por|cento|de|raiz|quadrada)(\s+(um|uma|dois|duas|tres|quatro|cinco|seis|sete|oito|nove|dez|onze|doze|treze|catorze|quatorze|quinze|dezesseis|dezessete|dezoito|dezenove|vinte|trinta|quarenta|cinquenta|sessenta|setenta|oitenta|noventa|cem|cento|duzentos|duzentas|trezentos|trezentas|quatrocentos|quatrocentas|quinhentos|quinhentas|seiscentos|seiscentas|setecentos|setecentas|oitocentos|oitocentas|novecentos|novecentas|mil|e|mais|menos|vezes|dividido|por|cento|de|raiz|quadrada))*$/;
    if(palavrasConta.test(n)&&/\b(mais|menos|vezes|dividido|por cento|raiz)\b/.test(n))return true;
    return false;
  }
  window.__zeusFixEhContaExplicita=ehContaExplicita;
  function calcular(raw){
    if(!ehContaExplicita(raw))return null;
    var t=' '+semAcento(raw)+' ';
    t=numerosPorExtenso(t.replace(/por ?cento de/g,' pctde ').replace(/por ?cento/g,' % '))
       .replace(/(\d),(\d)/g,'$1.$2')
       .replace(/raiz quadrada de/g,' sqrt ').replace(/raiz de/g,' sqrt ')
       .replace(/elevado a/g,' ^ ').replace(/a potencia de/g,' ^ ')
       .replace(/cosseno de/g,' cos ').replace(/seno de/g,' sin ').replace(/tangente de/g,' tan ')
       .replace(/logaritmo de/g,' log ').replace(/fatorial de/g,' fact ')
       .replace(/por ?cento de/g,' pctde ').replace(/%\s*de\b/g,' pctde ')
       .replace(/dividido por/g,' / ').replace(/vezes/g,' * ')
       .replace(/\bmais\b/g,' + ').replace(/\bmenos\b/g,' - ')
       .replace(/graus/g,' ').replace(/÷/g,' / ').replace(/×/g,' * ')
       .replace(/\bpi\b/g,' 3.141592653589793 ')
       .replace(/([()+\-*/^%])/g,' $1 ')
       .replace(/[^0-9.+\-*/^() %a-z]/g,' ');
    var toks=t.split(/\s+/).filter(function(w){
      return w&&(/^[0-9.]+$/.test(w)||/^[+\-*/^()]$/.test(w)||w==='pctde'||w==='%'||
        ['sqrt','sin','cos','tan','log','ln','fact'].indexOf(w)>=0);
    });
    var expr=[];
    toks.forEach(function(w){
      if(w==='pctde')expr.push('/','100','*');
      else if(w==='%')expr.push('/','100');
      else expr.push(w);
    });
    if(expr.length<2)return null;
    var pos=0;
    function fatorial(n){if(n<0||Math.floor(n)!==n||n>170)return NaN;
      var r=1;for(var k=2;k<=n;k++)r*=k;return r;}
    function primario(){
      var tk=expr[pos++];
      if(tk===undefined)return NaN;
      if(tk==='('){var v=soma();if(expr[pos]===')')pos++;return v;}
      if(tk==='-')return -primario();
      if(tk==='+')return primario();
      if(['sqrt','sin','cos','tan','log','ln','fact'].indexOf(tk)>=0){
        var a=primario();
        if(tk==='sqrt')return Math.sqrt(a);
        if(tk==='sin')return Math.sin(a*Math.PI/180);
        if(tk==='cos')return Math.cos(a*Math.PI/180);
        if(tk==='tan')return Math.tan(a*Math.PI/180);
        if(tk==='log')return Math.log10(a);
        if(tk==='ln')return Math.log(a);
        return fatorial(a);
      }
      var n=parseFloat(tk);return isNaN(n)?NaN:n;
    }
    function potencia(){var v=primario();
      while(expr[pos]==='^'){pos++;v=Math.pow(v,primario());}return v;}
    function produto(){var v=potencia();
      while(expr[pos]==='*'||expr[pos]==='/'){
        var op=expr[pos++],b=potencia();v=op==='*'?v*b:v/b;}return v;}
    function soma(){var v=produto();
      while(expr[pos]==='+'||expr[pos]==='-'){
        var op=expr[pos++],b=produto();v=op==='+'?v+b:v-b;}return v;}
    var r=soma();
    if(pos<expr.length||!isFinite(r))return null;
    return Math.round(r*1e10)/1e10;
  }
  window.__zeusFixCalcular=calcular;
  function fmtCalc(v){
    try{return v.toLocaleString('pt-BR',{maximumFractionDigits:6});}
    catch(e){return String(v).replace('.',',');}
  }

  /* v24 conversa natural (item 1): fora dos intents locais rapidos da
     previa (hora/chaveiro/joalheria/trade, que ja funcionam escrito),
     pergunta vai ao /conversa do servidor: memoria B2/R2 primeiro,
     web depois na voz dele, LLM so se web falhar, e salva pra proxima.
     Falhou/sem parear: cai no respondTo da previa, nada quebra. */
  function intentLocal(texto){
    var n=semAcento(texto);
    return !/diferenca entre|o que e (tempo|clima)|mesma temperatura|metal.*madeira|chance de chuva.*significa|significa.*chover/.test(n)&&/que horas|horas sao|que dia|data de hoje|calendario|dia da semana|chaveiro|guincho|joalheria|alianca|ouro|trade|saldo|posicao|meta do dia|clima|temperatura (em|de|agora|hoje)|previsao do tempo|vai chover|ta chovendo|esta chovendo|chover hoje|sensacao termica|quantos graus|ta calor|ta quente|ta frio|faz calor|faz frio|esquentou|esfriou|refrescou|tempo hoje|como ta o tempo|como esta o tempo|tamo ganhando|estamos ganhando|quanto falta pra meta|faltam quantos pra meta|entrou em alguma|tem alguma posicao|como ta a conta|dolar|euro|bitcoin|btc|cotacao/.test(n)||/\b(como|qual)\b.*\b(tempo|clima)\b/.test(n); /* v70 noticia fora do local: servidor busca e conta como amigo; previa crua/null nunca mais */
  }
  /* v65 Gemini pilares 1-2 no caminho vivo: janela curta (ultimas
     6 trocas) + topico ativo vao junto, so o relevante; correcao
     nova sobrescreve (aprenderCorrecao). Servidor que ignora campo
     extra nao quebra; o que usa, entende "e la?"/"muda isso". */
  var historicoCurto=[];
  function registrarTroca(quem,txt){
    historicoCurto.push({quem:quem,texto:String(txt||'').slice(0,1200)}); /* v158 follow-up: 240 cortava o pedido longo */
    /* v189 lista: janela de 12 perdia a lista criada antes na
       conversa; falas de lista ficam fixadas (max 6) alem da janela */
    var _fixas=historicoCurto.slice(0,-12).filter(function(x){return /\blista\b/i.test(x.texto);}).slice(-6);
    historicoCurto=_fixas.concat(historicoCurto.slice(-12));
  }
  window.__zeusFixHistorico=function(){return historicoCurto.slice();};
  /* v104: id do turno vai igual no POST e no poll; o servidor confere e
     nao entrega resposta de outro turno do mesmo pedido. */
  function novoTurnoId(){return String(Date.now())+'-'+Math.random().toString(36).slice(2,8);}
  /* v104: prazo ABSOLUTO na espera do pedido (antes: corrida sem prazo
     de fetch pendurado segurava a sessao). Aos 12s avisa que ainda esta
     entendendo e continua ate 30s; no teto descarta o pedido e fala
     um aviso honesto. Nenhum timer fica vivo. */
  var PEDIDO_PRAZO_MS=12000, PEDIDO_TETO_MS=30000, PEDIDO_INTERVALO_MS=350, PEDIDO_TETO_POLL_MS=4500;
  function descartarPedido(pid,turno){
    seguro('pedido-descartar',function(){
      try{var h={'X-Zeus-Token':token()};if(turno)h['X-Zeus-Conversa']=turno;
        fetch(url()+'/conversa/descartar?id='+encodeURIComponent(pid),{headers:h,signal:(typeof AbortController!=='undefined')?AbortSignal.timeout?AbortSignal.timeout(3000):undefined:undefined});}catch(e){}
    });
  }
  function esperarPedido(pid,texto,estado,entregar,desistir,turno,textoHash){
    var st=(estado&&typeof estado==='object')?estado:{inicio:Date.now(),n:0,request_state:'pending',ultimoFalha:''};
    function restante(){return (st.tetoMs||PEDIDO_TETO_MS)-(Date.now()-st.inicio);}
    function sair(outcome){
      if(outcome==='deadline_exceeded'||outcome==='transport_error'){
        if(!st.descartou){st.descartou=true;descartarPedido(pid,turno);}}
      desistir({poll_outcome:outcome,request_state:st.request_state||'unknown',tentativas:st.n});
    }
    var orc=restante();
    if(orc<=250){sair(st.ultimoFalha==='transport_error'?'transport_error':'deadline_exceeded');return;}
    if(!st.avisouLento&&Date.now()-st.inicio>=PEDIDO_PRAZO_MS){
      st.avisouLento=true; seguro('pedido-lento',function(){status('ainda entendendo');});}
    setTimeout(function(){
      var orcPoll=restante();
      if(orcPoll<=250){sair(st.ultimoFalha==='transport_error'?'transport_error':'deadline_exceeded');return;}
      var ctrl=(typeof AbortController!=='undefined')?new AbortController():null;
      var tetoPoll=Math.min(PEDIDO_TETO_POLL_MS,orcPoll);
      st.n++;
      var prazoEstourado=false, to=null, toRelogio=null;
      function fecharCorrida(){if(to){clearTimeout(to);to=null;}if(toRelogio){clearTimeout(toRelogio);toRelogio=null;}}
      if(ctrl)to=setTimeout(function(){prazoEstourado=true;try{ctrl.abort();}catch(e){}},tetoPoll);
      var relogio=new Promise(function(_,rejeitar){
        toRelogio=setTimeout(function(){prazoEstourado=true;rejeitar(new Error('poll_timeout'));},tetoPoll+50);});
      var h={'X-Zeus-Token':token()};if(turno)h['X-Zeus-Conversa']=turno;
      var corpo=Promise.resolve().then(function(){
        return fetch(url()+'/conversa/pronto?id='+encodeURIComponent(pid),{headers:h,signal:ctrl?ctrl.signal:undefined});})
      .then(function(x){
        if(x&&x.status===403){return {reparear:true};}
        if(!x||!x.ok)return null;
        /* corpo DENTRO da corrida: x.json() pendurado nao passa do prazo */
        return x.json();
      });
      Promise.race([corpo,relogio]).then(function(d){
        fecharCorrida();
        if(d&&d.reparear){sair('reparear');seguro('pronto-403',function(){reparearUmaVez();});return;}
        if(d&&d.request_state)st.request_state=d.request_state;
        if(d&&d.final&&d.resposta){if(String(d.versao_servidor||'').indexOf("v171")<0){telemetria('poll_servidor_velho_v168',String(d.versao_servidor||'sem_marcador').slice(0,60));sair('request_closed');return;}if(d.pedido!==pid||(d.turno&&turno&&d.turno!==turno)||(textoHash&&d.texto_hash&&d.texto_hash!==textoHash)){telemetria('pedido_atrasado_descartado');esperarPedido(pid,texto,st,entregar,desistir,turno,textoHash);return;}entregar(d);return;}
        st.ultimoFalha=d?'':'';
        if(d&&(d.request_state==='expired'||d.request_state==='unknown'||d.request_state==='discarded')){sair('request_closed');return;}
        esperarPedido(pid,texto,st,entregar,desistir,turno,textoHash);
      },function(e){
        fecharCorrida();
        if(prazoEstourado||(e&&e.name==='AbortError'))st.ultimoFalha='timeout';
        else st.ultimoFalha='transport_error';
        esperarPedido(pid,texto,st,entregar,desistir,turno,textoHash);
      });
    },Math.min(PEDIDO_INTERVALO_MS,Math.max(0,restante())));
  }
  window.__zeusFixEsperarPedido=esperarPedido;
  var _ponteStreamlit={};
  function conversaStreamlit(texto,tetoMs){
    return new Promise(function(res){
      var id=novoTurnoId();
      var teto=Math.min(Math.max(tetoMs||9000,1000),20000); /* sem piso de 45s: ponte morta nao segura a pergunta */
      var timer=setTimeout(function(){delete _ponteStreamlit[id];res(null);},teto);
      _ponteStreamlit[id]=function(r){clearTimeout(timer);res(r);};
      try{window.parent.postMessage({tipo:'zeus:pergunta',id:id,
        texto:String(texto||''),historico:historicoCurto.slice(-6)},'*');}
      catch(e){clearTimeout(timer);delete _ponteStreamlit[id];res(null);}
    });
  }
  try{window.addEventListener('message',function(e){
    var d=e&&e.data;
    if(!d||d.tipo!=='zeus:resposta'||!d.id)return;
    var fn=_ponteStreamlit[d.id];
    if(fn){delete _ponteStreamlit[d.id];
      fn({resposta:String(d.texto||''),acao:String(d.acao||'conversa'),versao_servidor:String(d.versao_servidor||''),rota:String(d.rota||'streamlit-direta-v153'),final:true,_turno:d.id});}
  });}catch(e){}
  window.__zeusFixConversaStreamlit=conversaStreamlit;
  function conversaServidor(texto,tetoMs,turnoFixo,contextoExtra){
    if(modoStreamlit()&&!_tokenStreamlit){
      /* Token pode chegar logo apos a tela abrir (postMessage no
         componente, fragmento na pagina direta): espera ate 2s.
         Dentro do iframe, cai na ponte do Streamlit. Na pagina
         DIRETA (top-level, sem pai) a ponte nao tem quem responda:
         esperar nela era o buraco de ~45s x2 do clima (21:09).
         Sem token aqui = erro honesto em segundos. */
      var dentroIframe=false;
      try{dentroIframe=(window.parent&&window.parent!==window);}catch(e){dentroIframe=true;}
      return new Promise(function(res){
        var t0=Date.now(); pedirToken();
        (function checa(){
          if(_tokenStreamlit){res(conversaServidor(texto,tetoMs,turnoFixo,contextoExtra));return;}
          if(Date.now()-t0>6000){
            telemetria('conversa_sem_token_v153',dentroIframe?'iframe':'direta');
            res({erroSemToken:true});return;} /* v153 nunca ponte/pre-via */
          pedirToken();
          setTimeout(checa,300);
        })();
      });
    }
    /* v104: prazo por REQUISICAO (AbortController), nao so corrida de
       promise. X-Zeus-Rapido=1: servidor responde no prazo da voz
       (atalho local na hora; resto vira pedido com fala curta). */
    var iid=zeusResetInteractionId();
    var ctrl=(typeof AbortController!=='undefined')?new AbortController():null;
    var teto=tetoMs||9000;
    var timer=ctrl?setTimeout(function(){try{ctrl.abort();}catch(e){}},teto):null;
    var turno=turnoFixo||novoTurnoId(); /* retry reusa o turno: servidor dedupe por turno, sem 2o pedido atrasado */
    telemetria('rota_direta_chamada_v153',ehCodigo(texto)?'codigo':'conversa');
    var _fotoUsada=window.__zeusFotoPendente; window.__zeusFotoPendente=null;
    var busca=fetch(url()+'/conversa-direta',{method:'POST',
      headers:{'Content-Type':'application/json','X-Zeus-Token':token(),
        'X-Zeus-Interaction-Id':iid,'X-Zeus-Rapido':'1',
        'X-Zeus-Conversa':turno},
      signal:ctrl?ctrl.signal:undefined,
      body:JSON.stringify({texto:texto,interaction_id:iid,contexto:Object.assign({
        topico:(Date.now()-ultimoTopicoTs<180000)?ultimoTopico:'',
        clarificacao:clarificacaoServidor||null,
        foto:(_fotoUsada&&_fotoUsada.base64)?_fotoUsada:null,
        ultimas:historicoCurto},contextoExtra||{})})})
      .then(function(r){if(timer)clearTimeout(timer);
        if(r.status===429){telemetria('conversa_429_v159');return {erro429:true};}
        if(r.status===403){window.__zeusFixConversa403=true;
          if(!modoStreamlit())seguro('conversa-403',function(){reparearUmaVez();});
          return {erro403:true};}
        return r.ok?r.json().then(function(j){if(j&&typeof j==='object'){j._turno=turno;window.__zeusVersaoServidor=String(j.versao_servidor||'');if(j.final!==false&&window.__zeusVersaoServidor.indexOf("v171")<0){telemetria('servidor_velho_v168',window.__zeusVersaoServidor.slice(0,60)||'sem_marcador');return {erroServidorVelho:true,versao_servidor:window.__zeusVersaoServidor};}}return j;}):(telemetria('rota_direta_v153_ausente',String(r.status)),null);})
      .catch(function(){if(timer)clearTimeout(timer);return null;});
    var tetoP=new Promise(function(res){setTimeout(function(){res(null);},teto+700);});
    return Promise.race([busca,tetoP]); /* nunca pendura a conversa */
  }
  window.__zeusFixConversa=conversaServidor;try{fetch(url()+'/prova').then(function(r){return r.ok?r.json():null;}).then(function(j){window.__zeusProvaServidor=j;telemetria('prova_servidor_v153',j?String(j.versao_servidor||'sem_marcador').slice(0,60):'ausente');}).catch(function(){telemetria('prova_servidor_v153','erro');});}catch(e){}
  var ultimoMe='', ultimoMeTs=0;
  var _filaConversa=[], _conversaOcupada=false; /* serial: resposta nunca cai na pergunta seguinte */
  var ultimaPergunta='', ultimaPerguntaTs=0;
  /* Erro nunca conta como respondido (Danilo 30/12 21:09): a bronca
     de repeticao so vale se a mesma pergunta JA foi entregue com
     sucesso. Falhou, repetir tenta de novo. */
  var ultimaPerguntaRespondida='', ultimaRespondidaTs=0;
  function marcarRespondida(txt){ultimaPerguntaRespondida=semAcento(txt).replace(/[^a-z0-9 ]/g,'').trim();ultimaRespondidaTs=Date.now();}
  function limparRespondidaSe(txt){var n=semAcento(txt).replace(/[^a-z0-9 ]/g,'').trim();if(n&&n===ultimaPerguntaRespondida){ultimaPerguntaRespondida='';ultimaRespondidaTs=0;}}
  window.__zeusFixRespondida=function(){return ultimaPerguntaRespondida;};
  function estadoBravo(){
    seguro('estado-bravo',function(){
      var ph=document.getElementById('phone');
      if(ph){ph.dataset.state='angry';}
      var img=document.getElementById('imgAngry');
      if(img&&img.classList)img.classList.add('show');
      status('está bravo ⚡');
      setTimeout(function(){seguro('bravo-esfria',function(){
        var p2=document.getElementById('phone');
        if(p2&&p2.dataset.state==='angry')p2.dataset.state='idle';
        var i2=document.getElementById('imgAngry');
        if(i2&&i2.classList)i2.classList.remove('show');});},6000);
    });
  }
  window.__zeusFixEstadoBravo=estadoBravo;
  function perguntaBoba(texto,calc){
    if(calc===null)return false;
    var n=semAcento(texto);
    /* conta trivial: um operador, numeros pequenos (1+1, um mais um) */
    var nums=n.match(/\d+(?:[.,]\d+)?/g);
    var ext=/\b(um|uma|dois|duas|tres|quatro|cinco)\b.*\b(mais|menos|vezes)\b.*\b(um|uma|dois|duas|tres|quatro|cinco)\b/.test(n);
    if(ext)return true;
    return !!(nums&&nums.length===2&&Math.abs(parseFloat(nums[0]))<=10&&Math.abs(parseFloat(nums[1]))<=10
      &&/\+|-|\*|x|mais|menos|vezes/.test(n)&&!/raiz|por ?cento|elevado|seno|cosseno/.test(n));
  }
  window.__zeusFixPerguntaBoba=perguntaBoba;
  function ehSlackEnviar(texto){
    var n=semAcento(texto);
    /* v50 ditado erra Slack -> Snapchat/slaque (Danilo 19/12 18:08):
       trata como Slack, a confirmacao na tela diz Slack #zeus */
    if(/\b(slack|snapchat|slaque|slacke|slec|islaque|eslaque)\b/.test(n)&&/\b(manda|mandar|mande|envia|enviar|envie|posta|postar|poste|escreve|escrever|escreva|avisa|avisar|avise|fala|falar)\b/.test(n))return true;
    /* v62 Danilo 11:14: "Manda uma msg para o Muse que sua voz nao
       voltou" nao tem a palavra Slack e caia em conversa generica.
       Acao+mensagem+destino da equipe = Slack, sem palavra magica. */
    return /\b(manda|mandar|mande|envia|enviar|envie|avisa|avisar|avise)\b/.test(n)
      &&/\b(msg|mensagem|recado|aviso)\b/.test(n)
      &&/\b(muse|equipe|canal|grupo)\b/.test(n);
  }
  window.__zeusFixEhSlackEnviar=ehSlackEnviar;
  /* v59 METODO LINGUISTICO (prints Grok/Gemini cobrados 20/12 00:42;
     fonte provada Gemini 16/12 4 pilares + 17/12 intencao pelo
     sentido): palavra isolada NAO e gatilho, e pista com peso.
     Intencao = acao+objeto+destino+contexto (ultimo topico).
     Composto ("toque 3 do Gustavo Lima e depois troca as melhores
     sertanejas") = uma intencao musical com 2 etapas, sem decorar
     frase. Follow-up curto resolve pelo topico ativo. */
  var ultimoTopico='', ultimoTopicoTs=0;
  function intencaoSentido(texto){
    var n=semAcento(texto);
    var ctx=(Date.now()-ultimoTopicoTs<180000)?ultimoTopico:'';
    function tem(re){return re.test(n)?1:0;}
    var esc={
      slack: 3*tem(/\b(slack|snapchat|slaque|slacke|slec|islaque|eslaque)\b/)
        +2*tem(/\b(equipe|canal|grupo|muse)\b/)
        +2*tem(/\b(manda|mandar|mande|envia|enviar|envie|posta|postar|avisa|avisar|avise|fala pra|falar pra|diz pra|dizer pra|escreve|escrever)\b/)
        +1*tem(/\b(msg|mensagem|recado|aviso)\b/),
      musica: 3*tem(/\b(spotify|playlist|curtidas?)\b/)
        +2*tem(/\b(toque|toca|tocar|poe|poem|coloca|bota|quero ouvir|ouvir|escutar)\b/)
        +2*tem(/\b(musicas?|sertanejas?|modao|album|cd|artista)\b/)
        +2*tem(/\b(pula|pular|proxima|anterior|volta|pausa|pausar|continua|troca|trocar)\b.*\b(musica|essa|isso)?\b/)
        +1*tem(/\b(melhores|volume|som)\b/),
      clima: 3*tem(/\b(clima|temperatura|previsao|chuva|chover|graus)\b/)
        +2*tem(/\b(tempo|quente|frio|sol)\b.*\b(hoje|agora|amanha|la|aqui)?\b/)
        +1*tem(/\b(ipatinga|patinga|patinho)\b/)
        +2*tem(/\b(como|qual)\b.*\b(tempo|clima)\b/)
    };
    if(/sua voz|volume da (sua )?voz/.test(n))esc.musica=0;
    esc.tiktok=3*tem(/\b(tiktok|tik tok|tic toc)\b/)+2*tem(/\b(video|post|postagem)\b/)+2*tem(/\b(curtidas?|likes?|views|visualizacoes|seguidores|postar|publicar|hypados?|bombou)\b/);
    if(esc.tiktok>=3)esc.musica=0; /* v79 TikTok/video manda, Spotify so musica */
    /* v65 intencao() do classificador Gemini em JS vivo: sentido =
       acao+objeto+comparacao/lugar+contexto; palavra isolada nao
       dispara. Foto so objeto+acao claros. */
    esc.busca=2*tem(/\b(busca|buscar|procura|procurar|acha|achar|onde|qual|quais|pesquisa|me fala|ve pra mim)\b/)
      +2*tem(/\b(preco|valor|quanto|custa|barato|barata|promocao|desconto)\b/)
      +2*tem(/\b(melhor|melhores|mais barato|mais barata|onde vende|vale a pena)\b/)
      +2*tem(/\b(alianca|argola|argolas|ouro|joia|joias|anel|corrente|tenis|celular|chaveiro|loja|lojas|joalheria|comprar|vende|vendem)\b/)
      +1*tem(/\b(ipatinga|patinga|patinho|perto|centro|bairro)\b/);
    esc.foto=2*tem(/\b(foto|imagem|print|retrato|selfie)\b/)
      +2*tem(/\b(edita|editar|melhora|melhorar|tira o fundo|remove|remover|apaga|recorta|clareia|escurece)\b/);
    if(esc.foto<4)esc.foto=0;
    /* v69 comando de conector e acao, nao conversa: objeto conhecido
       (repo/issue/PR/commit, e-mail/agenda) + verbo executa no
       servidor. Sem isso a frase do print caia em conversa e a
       previa respondia generico ("Aham, to acompanhando"). */
    esc.github=3*tem(/\b(github|repositorios?|repos?|issues?|pull requests?|prs?|commits?)\b/)
      +2*tem(/\b(lista|listar|mostra|mostrar|me diz|me fala|quantas?|quais|confere|checa|olha|busca|traz)\b/);
    if(esc.github<5)esc.github=0;
    esc.google=3*tem(/\b(e-?mails?|gmail|caixa de entrada|agenda|calendario|compromissos?)\b/)
      +2*tem(/\b(lista|listar|mostra|mostrar|me diz|me fala|quantos?|quais|confere|checa|olha|busca|traz|tenho)\b/);
    if(esc.google<5)esc.google=0;
    /* v70 noticia e pedido executavel de busca: objeto (noticia/
       baleia/mercado) + verbo de contar vai ao /conversa, nunca
       conversa fiada nem previa generica. */
    esc.noticia=3*tem(/\b(noticias?|manchete|novidades?)\b/)
      +2*tem(/\b(baleia|usdt|tether|mercado|cripto|bitcoin|btc|etf|guerra|bolsa|mundo)\b/)
      +2*tem(/\b(conta|contar|fala|falar|diz|dizer|rolou|aconteceu|pegando|rolando|atualiza|viu|mexeu|hoje|agora)\b/);
    if(esc.noticia<5)esc.noticia=0;
    /* contexto: follow-up curto ("e la?", "troca essa", "avisa eles")
       herda o topico ativo em vez de cair em conversa generica */
    if(ctx&&n.split(/\s+/).length<=6&&esc[ctx]!==undefined)esc[ctx]+=2;
    var tipo='conversa',melhor=0;
    esc.trade=3*tem(/\b(trade|saldo|posicao|meta)\b/)+2*tem(/\b(ganhando|perdendo|entrou|aberta|falta|faltam|conta|hoje|agora|como ta)\b/);
    if(esc.trade<5)esc.trade=0;
    ['tiktok','github','google','slack','musica','clima','busca','foto','noticia','trade'].forEach(function(k){if(esc[k]>melhor){melhor=esc[k];tipo=k;}});
    if(melhor<4)tipo='conversa';
    var etapas=(tipo==='musica'&&/\b(depois|em seguida|ai troca|e troca)\b/.test(n))?2:1;
    if(tipo!=='conversa'){ultimoTopico=tipo;ultimoTopicoTs=Date.now();}
    return {tipo:tipo,pontos:melhor,etapas:etapas,escores:esc};
  }
  window.__zeusFixIntencaoSentido=intencaoSentido;
  function extrairMensagemSlack(texto){
    var t=String(texto||'').trim();
    var m=t.match(/\bdizendo(?:\s+que)?\s*:?\s*(.+)$/i);
    if(m)return m[1].trim();
    m=t.match(/:\s*(.+)$/);
    if(m&&/slack|msg|mensagem/i.test(t.slice(0,m.index)))return m[1].trim();
    m=t.match(/\b(?:msg|mensagem|recado|aviso)\b[^]*?\bque\s+(.+)$/i);
    if(m)return m[1].trim();
    m=t.match(/\b(?:avisa|avisar|avise)\b[^]*?\bque\s+(.+)$/i);
    if(m)return m[1].trim();
    return '';
  }
  window.__zeusFixExtrairMensagemSlack=extrairMensagemSlack;
  function normalizarSlack(texto){
    var t=String(texto||'').replace(/\b(snapchat|slaque|slacke|slec|islaque|eslaque)\b/gi,'Slack');
    /* v62 servidor so executa com a palavra Slack + "dizendo:"; a
       frase natural do Danilo vira comando explicito aqui, com a
       mensagem dele intacta depois do "que". */
    var msg=extrairMensagemSlack(t);
    if(msg&&!/\bdizendo\b/i.test(t))
      return 'Manda uma mensagem no Slack #zeus dizendo: '+msg;
    if(msg&&!/slack/i.test(t))
      return 'Manda uma mensagem no Slack #zeus dizendo: '+msg;
    return t;
  }
  window.__zeusFixNormalizarSlack=normalizarSlack;
  function executarSlack(texto){
    var cmd=normalizarSlack(texto);
    /* v62 /comando devolve acao+ts do Slack; /conversa apagava a
       prova e a confirmacao virava palavra sem lastro. */
    var busca=fetch(url()+'/comando',{method:'POST',
      headers:{'Content-Type':'application/json','X-Zeus-Token':token()},
      body:JSON.stringify({texto:cmd})})
      .then(function(r){
        if(r.status===403)return {erro403:true};
        return r.ok?r.json():null;})
      .catch(function(){return null;});
    var teto=new Promise(function(res){setTimeout(function(){res(null);},20000);});
    Promise.race([busca,teto]).then(function(r){
      if(r&&r.erro403){
        guardarSlackPendente(cmd);
        registrarErro('mandar no Slack','HTTP 403','a ligacao com o servidor venceu','guardar o pedido e mandar sozinho ao parear',false);
        var aviso403='Guardei seu pedido do Slack, Danilo. Mando assim que a ligacao voltar, sem voce repetir.';
        bolha('zeus',aviso403); falarJarvis(aviso403);
        status('te esperando'); return;
      }
      if(!(r&&r.acao==='slack_enviar'&&r.ts))
        registrarErro('mandar no Slack',(r&&r.acao)||'rede/servidor',
          (r&&r.resposta)||'o servidor nao confirmou o envio com prova',
          'guardar a verdade na tela, sem fingir que mandei',false);
      var resp;
      if(r&&r.acao==='slack_enviar'&&r.ts)
        resp=r.resposta; /* prova: servidor confirmou com ts do Slack */
      else if(r&&r.resposta)
        resp=r.resposta; /* verdade do servidor: sem token/canal/erro */
      else
        resp='Nao consegui falar com meu servidor agora, Danilo. Nao mandei nada no Slack.';
      bolha('zeus',resp); falarJarvis(resp); status('te esperando');
    });
  }
  window.__zeusFixExecutarSlack=executarSlack;
  /* v69 conector generico (GitHub/Google): comando claro vai direto
     pro /comando do servidor e a resposta com dado real e falada e
     escrita. Falha = erro especifico visivel com etapa e tentativa
     seguinte. Nunca cai na previa generica, nunca backchannel. */
  function ehComandoConector(texto){
    var tipo=intencaoSentido(texto).tipo;
    return (tipo==='github'||tipo==='google'||tipo==='tiktok')?tipo:'';
  }
  window.__zeusFixEhComandoConector=ehComandoConector;
  function executarConector(texto,tipo){
    var nome=tipo==='github'?'GitHub':(tipo==='tiktok'?'TikTok':'Google');
    var busca=fetch(url()+'/comando',{method:'POST',
      headers:{'Content-Type':'application/json','X-Zeus-Token':token()},
      body:JSON.stringify({texto:texto})})
      .then(function(r){
        if(r.status===403)return {erro403:true};
        return r.ok?r.json():null;})
      .catch(function(){return null;});
    var teto=new Promise(function(res){setTimeout(function(){res(null);},30000);});
    Promise.race([busca,teto]).then(function(r){
      var resp;
      if(r&&r.erro403){
        registrarErro('executar no '+nome,'HTTP 403','a ligacao com o servidor venceu','colar o codigo novo do Telegram e pedir de novo',false);
        resp='Danilo, parei na etapa de falar com meu servidor pra executar no '+nome+': a ligacao venceu. Pede de novo em seguida que eu executo.';
      }else if(r&&r.resposta){
        resp=r.resposta; /* dado real ou verdade especifica do servidor */
        if(/_erro|_sem_/.test(String(r.acao||'')))
          registrarErro('executar no '+nome,String(r.acao),resp,'seguir a tentativa indicada na tela',false);
      }else{
        registrarErro('executar no '+nome,'rede/servidor','o servidor nao respondeu em 30s','pedir de novo daqui a pouco',false);
        resp='Danilo, tentei executar no '+nome+' e meu servidor nao respondeu. Tenta em seguida: pede de novo daqui a pouco que eu confiro.';
      }
      registrarTroca('zeus',resp);
      bolha('zeus',resp); falarJarvis(resp); status('te esperando');
    });
  }
  window.__zeusFixExecutarConector=executarConector;
  var clarificacaoPendente=null;
  var clarificacaoServidor=null; /* v83 pergunta curta do servidor; resposta volta com contexto */
  function rotear(texto,_jaNaFila){
    liberarAudio(); desbloquearPlayer(); /* v52 comando do Danilo libera voz; sem depender de pointerdown capturado */
    if(!_jaNaFila)bolha('me',texto); /* v190 fila: ja bolhou/registrou ao enfileirar */
    /* v62 Claudio: correcao vira vocabulario pessoal, nao executa o erro */
    var aprendido=ehCodigo(texto)?null:aprenderCorrecao(texto); /* v136 */
    if(aprendido&&/\bnao\b.*\b(eu disse|e|era)\b|\bcorrige\b/i.test(semAcento(texto))){
      var respAprendi='Aprendi: '+aprendido+'. Da proxima vez entendo assim, sem voce repetir.';
      bolha('zeus',respAprendi); falarJarvis(respAprendi); status('te esperando'); return;
    }
    var analiseClaudio=analisarIntencao(texto);
    if(ehCodigo(texto)){clarificacaoPendente=null;clarificacaoServidor=null;}
    if(clarificacaoPendente&&!(semAcento(texto).split(/\s+/).length>=5&&/\b(pix|farmacia|drogaria|qual|onde|como|quando|limite|madrugada)\b/.test(semAcento(texto)))){
      var respClar=semAcento(texto),pend=clarificacaoPendente;clarificacaoPendente=null;
      if(pend.ambiguidade==='curtidas'){
        if(/\b(1|primeira|tiktok|video)\b/.test(respClar)){executarConector('quantas curtidas tem meu ultimo video do TikTok?','tiktok');return;}
        comandoSpotify('toca minhas curtidas no Spotify');return;
      }
      if(pend.ambiguidade==='seguidores'){
        if(/\b(1|primeira|tiktok)\b/.test(respClar)){executarConector('quantos seguidores eu tenho no TikTok?','tiktok');return;}
        var respInsta='Instagram eu ainda não leio seguidores por aqui, Danilo. Não vou inventar número.';
        bolha('zeus',respInsta);falarJarvis(respInsta);status('te esperando');return;
      }
      if(pend.ambiguidade==='volume'){
        if(/\b(1|primeira|voz|sua)\b/.test(respClar)){rotear('aumenta o volume da sua voz');return;}
        comandoSpotify('aumenta o volume do Spotify');return;
      }
      if(pend.ambiguidade==='pausa'){
        if(/\b(1|primeira|musica|spotify)\b/.test(respClar)){comandoSpotify('pausa a musica no Spotify');return;}
        var respVid='Qual vídeo, Danilo? Me diz onde ele tá tocando que eu não mexo no escuro.';
        bolha('zeus',respVid);falarJarvis(respVid);status('te esperando');return;
      }
      if(/\b(1|primeira|slack|equipe)\b/.test(respClar)&&pend.mensagem){
        executarSlack('Manda uma mensagem no Slack #zeus dizendo: '+pend.mensagem);return;
      }
      var respAnotado=pend.destrutiva
        ?'Nao apaguei nem paguei nada, Danilo. Me diz o nome exato do que e que eu confirmo antes.'
        :'Beleza, deixo anotado aqui na conversa. Nao mandei nada pra fora.';
      bolha('zeus',respAnotado); falarJarvis(respAnotado); status('te esperando'); return;
    }
    if(clarificacaoPendente)clarificacaoPendente=null; /* v125 assunto novo nao e resposta a clarificacao */
    if(analiseClaudio.needs_clarification&&analiseClaudio.destrutiva){ /* v83 regra so trava destrutiva */
      clarificacaoPendente={mensagem:analiseClaudio.entities.mensagem
        ||extrairMensagemSlack(texto),destrutiva:analiseClaudio.destrutiva,
        ambiguidade:analiseClaudio.entities.ambiguidade,original:texto};
      bolha('zeus',analiseClaudio.clarification_question);
      falarJarvis(analiseClaudio.clarification_question); status('te esperando'); return;
    }
    /* v46: slack_enviar PRIMEIRO, antes de anti-repeticao/calc/Spotify/
       conectores/memoria da previa. Repetir o comando manda de novo.
       Sem fallback pra previa (ela abria Conectores); falha = verdade. */
    if(false){ /* v83 Slack interpreta no servidor, sem palavra magica no cliente */telemetria('intent_slack');
      ultimaPergunta=''; ultimaPerguntaTs=0;
      var cmdSlack=normalizarSlack(texto);
      if(!pareado()){
        /* v50 comando guardado + caixinha aberta na hora; ao parear
           executa sozinho (antes: pedido morria aqui) */
        guardarSlackPendente(cmdSlack);
        bolha('zeus','Guardei seu pedido do Slack, Danilo. Mando assim que a ligacao voltar, sem voce repetir.');
        status('te esperando'); pedirPareamento(); return;
      }
      executarSlack(cmdSlack);
      return;
    }
    /* v69 GitHub/Google antes de conversa/previa: comando claro de
       conector executa ou mostra erro especifico. Backchannel so
       pra conversa fiada sem pedido executavel. */
    var tipoConector=''; /* v83 conector interpreta no servidor */
    if(tipoConector){telemetria('intent_'+tipoConector);
      ultimaPergunta=''; ultimaPerguntaTs=0;
      registrarTroca('danilo',texto);
      if(!pareado()){
        var nomeCon=tipoConector==='github'?'GitHub':(tipoConector==='tiktok'?'TikTok':'Google');
        var avisoCon='Danilo, parei na etapa de falar com meu servidor pra executar no '+nomeCon+'. Pede de novo em seguida que eu executo.';
        bolha('zeus',avisoCon); falarJarvis(avisoCon);
        status('te esperando'); pedirPareamento(); return;
      }
      executarConector(texto,tipoConector);
      return;
    }
    /* v62 metodo Gemini no caminho que Danilo testa: intencao pelo
       sentido executa/responde curto e natural ANTES de conversa
       generica do servidor/previa. Grok nao localizado: nao inventa. */
    var nRoteia=semAcento(texto);
    var ehCod141=ehCodigo(texto); /* v141 codigo vai direto ao servidor/sandbox */
    /* Iris v164: data local so pergunta pura; v165 correcao 80 tambem vai ao servidor; 86 clima/moto e 88
       hora/Natal vao ao servidor (v163 viravam so data). */
    if(!ehCod141&&/(que dia|qual dia|qual e o dia|data de hoje|que data|dia e hoje|dia da semana)/.test(nRoteia)&&!/clima|chuva|moto|fim de semana|belo horizonte|que horas|horas sao|natal|compara|temperatura|certo|certa|correcao|corrigid|errada|ficou/.test(nRoteia)){
      var respData='Hoje é '+new Date().toLocaleDateString('pt-BR',
        {weekday:'long',day:'numeric',month:'long',year:'numeric'})+', Danilo.';
      bolha('zeus',respData); falarJarvis(respData); status('te esperando'); return;
    }
    if(!ehCod141&&/\bqual (foi )?o erro\b|\bo que falhou\b|\bqual erro\b/.test(nRoteia)){
      var respErro=textoUltimoErro();
      bolha('zeus',respErro); falarJarvis(respErro); status('te esperando'); return;
    }
    if(!ehCod141&&/sua voz nao voltou|voce nao (ta|esta) falando|nao (to|estou) ouvindo (sua|a) voz|voz nao (sai|voltou)/.test(nRoteia)){
      ultimoTopico='voz'; ultimoTopicoTs=Date.now();
      var respVoz=ultimoErro?('Eu sei. '+textoUltimoErro()+' Vou tentar falar esta resposta agora.')
        :'Eu sei, a voz nao saiu. Vou tentar falar esta resposta agora e, se falhar, mostro o erro aqui na tela.';
      bolha('zeus',respVoz); falarJarvis(respVoz); status('te esperando'); return;
    }
    if(!ehCod141&&/(volume|sua voz|fala mais alto)/.test(nRoteia)&&/(sua voz|volume da (sua )?voz|fala mais alto)/.test(nRoteia)){
      ultimoTopico='voz'; ultimoTopicoTs=Date.now();
      seguro('volume-voz-max',function(){
        try{localStorage.setItem('zeusVozVolume','100');}catch(e){}
        try{if(navigator.audioSession)navigator.audioSession.type='playback';}catch(e){}
        var a=document.getElementById('vozPlayer');
        if(a)comVozPlayerInterno(function(){a.volume=1.0;a.muted=false;});
      });
      var respVol='Pronto, minha voz tá no máximo, cem por cento.';
      bolha('zeus',respVol); falarJarvis(respVol); status('te esperando'); return;
    }
    var calc=null;
    if(!ehCod141)seguro('calc',function(){calc=calcular(texto);});
    var normP=semAcento(texto).replace(/[^a-z0-9 ]/g,'').trim();
    var _ehAnuncio31=/\b(aluguel|alugar|imovel|apartamento|casa|roteador|wi-?fi ?6|anuncio|preco|comprar|loja|oferta|betania|bethania|vagalume)\b/.test(nRoteia); /* correcao16 bloco31: repetir anuncio vai ao servidor/cache, nunca dedup cliente */
    var _ehCont32=/\b(nao entendi|me explica|explica melhor|explica de novo|como assim|me fala de novo|fala de novo|diz de novo|releia|leia de novo|o que voce falou|resume isso)\b/.test(nRoteia); /* bloco32: continuacao repetida vai ao servidor, nunca dedup cliente */
    var _ehRelogio34=/\b(que horas|hora agora|horas agora|qual a hora|que dia|qual a data|data de hoje|dia da semana|daqui a [0-9]+ dias?)\b/.test(nRoteia); /* bloco34: repetir relogio/data vai ao servidor, nunca dedup cliente */
    var _ehComandoRep=_ehRelogio34||_ehCont32||_ehAnuncio31||ehSpotify(texto)||intencaoSentido(texto).tipo==='musica'||/\b(lista|faltantes?|o que falta)\b/.test(nRoteia);
    var repetida=!_ehComandoRep&&!!(normP&&normP===ultimaPerguntaRespondida&&Date.now()-ultimaRespondidaTs<180000); /* conversa17: repetir comando e ordem, nao pergunta repetida */
    ultimaPergunta=normP; ultimaPerguntaTs=Date.now();
    if(!ehCod141&&repetida&&calc===null){
      estadoBravo();
      var respR='😡 ⚡ Isso de novo, Danilo? Já respondi. Presta atenção e manda outra.';
      bolha('zeus',respR); falarJarvis(respR,true); return;
    }
    if(calc!==null){
      if(perguntaBoba(texto,calc)||repetida){
        estadoBravo();
        var respB='😡 ⚡ '+fmtCalc(calc)+'. Sério, Danilo? Um deus do Olimpo pra isso. Manda uma de verdade.';
        bolha('zeus',respB); falarJarvis(respB,true); return;
      }
      var resp='Dá '+fmtCalc(calc)+', Danilo. Conta fechada, sem drama.';
      bolha('zeus',resp); falarJarvis(resp); status('te esperando'); return;
    }
    /* Iris v165: Spotify composto (81-84 melhores/curtidas/
       original/fila/confirmar/depois/generos) vai a conversa pro
       servidor resolver fila nomeada sem tocar; /comando direto
       so comando simples (pausa/proxima/volume). */
    /* Iris conversa17: SEM atalho Spotify no cliente. Composto ou
       simples, musica vai ao servidor /conversa-direta: serializa
       com a lista, registra historico e guarda pendente do dono
       sem aparelho (TV desligada). O atalho /comando respondia
       fora de ordem e a lista nao via fila/TV (v200 igual). */
    if(!ehCod141&&(ehSpotify(texto)||intencaoSentido(texto).tipo==='musica'))telemetria('intent_spotify_servidor');
    spotifySilencioAte=0;window.__zeusSpotifySilencioAte=0;
    /* v23: resposta em texto SEM fala (pickVoice nulo -> clipe 404 ->
       silencio). Vigia a bolha nova do Zeus e fala via Jarvis se a
       previa nao falar; dedupe do tocarTts evita voz dobrada. */
    /* v29 (teste 19:04 dolar): a previa poe "Um instante..." numa
       bolha e DEPOIS troca o texto da MESMA bolha pela resposta.
       A vigia antiga parava na primeira bolha (falava o "um
       instante" e encerrava): a resposta aparecia escrita e nunca
       era lida. Agora vigia a bolha ate o texto FINAL e fala ele
       ao chegar, sem esperar Danilo falar de novo. Vale pra toda
       busca da previa: dolar/euro/btc, clima, ouro, noticia,
       chaveiro/guincho, alianca, pesquisa. Dedupe do tocarTts
       evita voz dobrada se a previa tambem falar. */
    seguro('vigia-resposta-final',function(){
      var chat=document.getElementById('chat'); if(!chat)return;
      var msgs0=chat.querySelectorAll?chat.querySelectorAll('.msg.zeus'):[];
      var antes=msgs0.length;
      var antesTxt=antes?String(msgs0[antes-1].textContent||'').trim():'';
      var tentativas=0, ultimoTxt='';
      var iv=setInterval(function(){
        tentativas++;
        var msgs=chat.querySelectorAll?chat.querySelectorAll('.msg.zeus'):[];
        if(msgs.length){
          var txt=String(msgs[msgs.length-1].textContent||'').trim();
          /* v35: bolha nova OU texto trocado na MESMA bolha (clima
             20:30: final ja presente, vigia antiga nao via) */
          var nova=(msgs.length>antes)||(txt&&txt!==antesTxt);
          /* conversa19: bolhaStream revela frase a frase; a vigia
             falava a bolha PARCIAL (truncada) e duplicava com a
             fala do entregar. Espera o stream acabar. */
          if(nova&&txt&&txt!==ultimoTxt&&Date.now()<(window.__zeusStreamAte||0)){
            /* stream revelando: nao fala parcial, segue vigiando */
          }else if(nova&&txt&&txt!==ultimoTxt){
            ultimoTxt=txt;
            var buscando=/^um instante/i.test(txt);
            if(!buscando){
              limparPensando();
              if(Date.now()>spotifySilencioAte)falarJarvis(txt);
              clearInterval(iv);return;
            }
          }
        }
        if(tentativas>1800){limparPensando();clearInterval(iv);}
      },25);
    });
    var viaPrevia=function(){
      seguro('respondTo',function(){
        if(window.__zeusTest&&window.__zeusTest.respondTo)
          window.__zeusTest.respondTo(texto);
      });
    };
    /* v191 regressao fila/lista: registrar ao ENFILEIRAR punha o
       pedido no historico ANTES da resposta anterior (ordem errada:
       replay lista aplicava o pedido cedo e a fila via o pedido ja
       dito). Rollback da rota: bolha ao enfileirar (Danilo ve o
       pedido), registrarTroca so na EXECUCAO, depois da fila. */
    if(_conversaOcupada){_filaConversa.push(texto);telemetria('conversa_fila',String(_filaConversa.length));status('ainda entendendo');return;}
    registrarTroca('danilo',texto);
    var tipo65=intencaoSentido(texto).tipo;
    var executavel=!ehCodigo(texto)&&(tipo65==='noticia'||tipo65==='busca'||tipo65==='foto');
    if(executavel&&!pareado()){
      var nomeExec=tipo65==='noticia'?'buscar a noticia':(tipo65==='foto'?'mexer na foto':'buscar isso');
      registrarErro(nomeExec,'sem pareamento','a ligacao com meu servidor ainda nao pareou','colar o codigo do Telegram e pedir de novo',false);
      var avisoExec='Danilo, parei na etapa de '+nomeExec+'. Pede de novo em seguida que eu executo.';
      bolha('zeus',avisoExec); falarJarvis(avisoExec);
      status('te esperando'); pedirPareamento(); return;
    }
    if(true){ /* v153 cliente sem bypass: toda pergunta vai a rota direta; sem token espera/erro honesto, nunca previa */
      _conversaOcupada=true;
      var _finalizou=false;
      function finalizarConversa(){if(_finalizou)return;_finalizou=true;try{clearTimeout(_watchdog);}catch(e){} _conversaOcupada=false;
        status('te esperando');
        var prox=_filaConversa.shift();if(prox)setTimeout(function(){rotear(prox,true);},50);}
      var _watchdog=setTimeout(function(){if(!_finalizou){telemetria('conversa_watchdog_v159');finalizarConversa();}},200000); /* v158 > teto POST+poll+retry: watchdog nao solta fila com poll vivo (resposta atrasada na pergunta seguinte) */
      /* v104 primeiro som rapido: pede com prazo curto. Atalho local
         volta final=true na hora; cadeia longa devolve final=false +
         pedido, o cliente fala "Ja te respondo" e entrega a resposta
         completa quando chega. Falha/timeout = texto honesto, nada mudo. */
      function entregar(r){if(_finalizou){telemetria('entrega_atrasada_descartada_v159');return;}
        /* Iris v134 busca local: servidor pediu localizacao. Pede GPS
           tempo real (permissao do aparelho, maximumAge:0), coords so
           nesta requisicao; negou/indisponivel = pergunta a cidade. */
        if(r.acao==='pedir_localizacao'){
          bolha('zeus',String(r.resposta||'Me libera sua localizacao ai, Danilo.'));
          falarJarvis(humanizarFala(r.resposta));
          var reenviarLocal=function(ctxExtra){
            conversaServidor(texto,20000,null,ctxExtra).then(function(r2){
              if(r2&&r2.resposta&&r2.final!==false)entregar(r2);
              else if(r2&&r2.final===false&&r2.pedido){
                bolha('zeus',r2.resposta||'Ja te respondo.');
                falarJarvis(r2.resposta||'Ja te respondo.');
                esperarPedido(r2.pedido,texto,{inicio:Date.now(),n:0,request_state:'pending',ultimoFalha:'',tetoMs:120000},entregar,desistir,r2._turno,r2.texto_hash);
              }else desistir({});
            });};
          var fallbackCidade=function(){
            telemetria('localizacao_negada_fallback_cidade');
            var cidade=null;
            try{cidade=window.prompt('Nao consegui sua localizacao. Qual cidade eu uso na busca?');}catch(e){}
            if(cidade&&String(cidade).trim())reenviarLocal({cidade_local:String(cidade).trim()});
            else{bolha('zeus','Sem localizacao e sem cidade eu nao busco perto, Danilo. Me fala a cidade que eu procuro na hora.');
              falarJarvis('Sem localizacao e sem cidade eu nao busco perto, Danilo. Me fala a cidade que eu procuro na hora.');
              status('te esperando'); finalizarConversa();}
          };
          if(!navigator.geolocation){fallbackCidade();return;}
          navigator.geolocation.getCurrentPosition(
            function(p){telemetria('localizacao_ok');
              reenviarLocal({localizacao:{lat:p.coords.latitude,lon:p.coords.longitude}});},
            function(){fallbackCidade();},
            {enableHighAccuracy:true,timeout:10000,maximumAge:0});
          return;
        }
        if(!/erro|falha/.test(String(r.acao||'')))marcarRespondida(texto);
        else limparRespondidaSe(texto);
        var respBolha=String(r.resposta||''); /* bolha: texto do servidor intacto, URL clicavel; humanizarFala apaga URL e personalidadeAmigo emenda gancho/oferta */
        var respNatural=humanizarFala(r.resposta);
        registrarTroca('zeus',respBolha);
        if(r.acao==='clarificacao'){clarificacaoServidor={original:texto,pergunta:r.resposta,opcoes:r.opcoes||[]};}
        else clarificacaoServidor=null;
        if(/^spotify_/.test(String(r.acao||''))){
          mostrarCaixaSpotify('Spotify',respNatural.slice(0,60),r.capa||'');
          bolhaStream('zeus',respBolha,null);
          if(r.falar){spotifySilencioAte=0;window.__zeusSpotifySilencioAte=0;
            var _ft=String(r.falar_texto||respNatural.split('\n').pop()||'');
            vigiaGlobalTxt=_ft;falarJarvis(_ft);}
        }else{
          bolhaStream('zeus',respBolha,function(frase){falarJarvis(frase);});
        }
        status('te esperando'); finalizarConversa();
      }
      function desistir(motivo){if(_finalizou){telemetria('desistir_atrasado_descartado_v159');return;}
        limparRespondidaSe(texto);
        var m=motivo||{};
        if(m.poll_outcome==='reparear')return; /* repareamento ja falou */
        var causa=(m.poll_outcome==='transport_error')?
          'a ligacao falhou no meio da espera':
          ((m.request_state==='expired'||m.request_state==='unknown'||
            m.request_state==='discarded')?
            'o pedido venceu antes de ficar pronto':
            'a resposta nao ficou pronta no prazo');
        var honesto='Danilo, travei pra te responder essa agora. Nao vou inventar: pede de novo daqui a pouco.';
        if(m.poll_outcome==='deadline_exceeded')
          honesto='Danilo, essa eu nao consegui responder a tempo e deixei esse pedido de lado: a resposta nao vem mais. Nao vou inventar: pede de novo que eu tento outra vez.';
        registrarErro('responder sua fala',m.poll_outcome||'demorou demais',causa,'pedir de novo daqui a pouco',false);
        registrarTroca('zeus',honesto);
        bolha('zeus',honesto); falarJarvis(honesto); status('te esperando'); finalizarConversa();
      }
      /* v107 primeiro som sem esperar o prazo do servidor (1,2s) +
         RTT: se em 800ms a resposta nao voltou e o ACK ja esta em
         cache, fala o ACK agora; a resposta completa enfileira
         atras dele. O ACK do servidor (final=false) depois cai no
         dedupe do tocarTts (mesmo texto) e nao repete. Sem cache,
         nao fala nada aqui: sintetizar competiria com a conversa. */
      var ackTimerV107=setTimeout(function(){
        try{var ackCache=cacheTts['N:'+FRASE_ACK_VOZ];
          if(ackCache&&ackCache.size&&audioLiberado&&!tocandoTts&&!falandoAudivel()){
            telemetria('voz_ack_cliente_cache'); falarJarvis(FRASE_ACK_VOZ);}}catch(e){}
      },800);
      var _tentativaConversa=0, _turnoConversa=novoTurnoId();
      function tentarConversa(){
      var _local=intentLocal(texto);
      var _teto=(ehCodigo(texto)||texto.length>120||/roteador|wi-?fi 6|compar/i.test(texto))?45000:(_local?(_tentativaConversa?9000:7000):20000); /* pergunta livre falada: POST nao morre em 9s */
      conversaServidor(texto,_teto,_turnoConversa).then(function(r){
        clearTimeout(ackTimerV107);
        if(r&&r.resposta&&r.final!==false){
          entregar(r);
        }else if(r&&r.final===false&&r.pedido){
          telemetria('voz_ack_pedido');
          bolha('zeus',r.resposta||'Ja te respondo.');
          falarJarvis(r.resposta||'Ja te respondo.'); /* fala curta agora */
          esperarPedido(r.pedido,texto,{inicio:Date.now(),n:0,request_state:'pending',ultimoFalha:'',tetoMs:_local?60000:120000},entregar,desistir,r._turno,r.texto_hash);
        }else if(r&&r.erroServidorVelho){limparRespondidaSe(texto);var erroVelho='Danilo, o servidor que respondeu ainda nao e o novo v168. Nao vou entregar resposta velha nem inventar: reinicia o Zeus e pede de novo.';bolha('zeus',erroVelho);falarJarvis(erroVelho);status('te esperando');finalizarConversa();}else if(r&&(r.erroSemToken||r.erro403)){
          limparRespondidaSe(texto);
          telemetria(r.erro403?'conversa_403':'conversa_sem_token_final');
          var erroTok='Danilo, minha ligacao com o servidor venceu aqui. Abre o Zeus pelo Streamlit e aperta na barra azul Abrir o Zeus falando, que eu respondo na hora. Nao precisa codigo.';
          registrarErro('responder sua fala',r.erro403?'token vencido':'sem token','pagina direta sem ligacao valida','abrir pelo Streamlit barra azul',false);
          registrarTroca('zeus',erroTok);
          bolha('zeus',erroTok); falarJarvis(erroTok); status('te esperando'); finalizarConversa();
        }else if(r&&r.erro429&&_tentativaConversa<3){_tentativaConversa++;telemetria('conversa_retry_429_v159',String(_tentativaConversa));setTimeout(tentarConversa,2000*_tentativaConversa);}else if(!_tentativaConversa){
          /* Danilo 21:16: pergunta diferente falada nao pode morrer
             na primeira falha de rede/teto: repete 1x (local e livre). */
          /* Danilo 30/12 21:01: clima/ferramenta local nao vira bolha
             de erro na primeira falha de rede: repete 1x com teto
             maior (servidor responde clima direto do cache). */
          _tentativaConversa++; telemetria('conversa_retry_local');
          setTimeout(tentarConversa,600);
        }else{
          /* v71 pedido executavel/noticia NUNCA cai no generico da
             previa: erro especifico com etapa e tentativa seguinte */
          var nomeExec2=tipo65==='noticia'?'buscar a noticia':(tipo65==='foto'?'mexer na foto':(tipo65==='busca'?'buscar isso':'responder isso'));
          limparRespondidaSe(texto);
          registrarErro(nomeExec2,'rede/servidor','meu servidor nao respondeu em '+Math.round(_teto/1000)+'s','pedir de novo daqui a pouco',false);
          var erroExec='Danilo, tentei '+nomeExec2+' e meu servidor nao respondeu. Tenta em seguida: pede de novo daqui a pouco que eu confiro na hora.';
          registrarTroca('zeus',erroExec);
          bolha('zeus',erroExec); falarJarvis(erroExec); status('te esperando'); finalizarConversa();
        }
      });
      }
      tentarConversa();
    } /* v153 sem viaPrevia */
  }
  window.__zeusFixRotear=rotear;
  seguro('ponte-nativa',function(){
    var nativo=function(quem,texto){
      texto=(texto||'').trim(); if(!texto)return;
      if(quem==='parcial'||quem==='interim'){mostrarInterim(texto+' …');return;}
      if(!(quem==='me'&&ehSpotify(texto)))cortarNativo();
      limparInterim();
      if(quem!=='me')return; /* fala nativa: sem balao, sem voz */
      var agora=Date.now();
      if(texto===ultimoMe&&agora-ultimoMeTs<4000)return;
      ultimoMe=texto; ultimoMeTs=agora;
      rotear(texto);
      if(auto)interimOuvindo();
    };
    try{
      Object.defineProperty(window,'zeusNativo',{
        configurable:true,get:function(){return nativo;},set:function(){}});
    }catch(e){window.zeusNativo=nativo;}
    window.__zeusFixNativo=nativo;
  });

  /* 3) Telefoninho/microfone: unico dono do toque (captura na janela,
     antes da previa e da ponte nativa). Grava em pedacos curtos ->
     /stt -> textinho da transcricao aparece embaixo conforme ele fala
     (bolha interim igual a previa/Muse) -> respondTo.
     Barge-in: Zeus falando e Danilo falou por cima (nivel alto
     sustentado, acima do eco) ou tocou no telefoninho/mic: cala na
     hora e escuta a fala nova. So esses dois botoes sao
     interceptados; todo o resto e da previa. */
  var auto=false, gravando=false, rec=null, streamAtual=null;
  var ultimaAtividadeEscuta=0, srComecou=false; /* Hefesto mic v174: sessao morta nao prende gravando */
  function escutaViva(){return gravando&&(srRec||streamAtual||pararSessaoAtual)&&Date.now()-ultimaAtividadeEscuta<8000;}
  var micMudo=false, autoAntesMudo=false; /* v74 mute dele: Zeus fala, nao escuta */
  var interimEl=null, parcial='', utteranceAtiva=false;
  function barraTranscricao(txt){
    seguro('transcricao-ao-vivo',function(){
      var barra=document.getElementById('zeusTranscricaoAoVivo');
      if(!barra){
        barra=document.createElement('div');
        barra.id='zeusTranscricaoAoVivo';
        barra.setAttribute('aria-live','polite');
        var composer=document.getElementById('composer');
        if(composer&&composer.parentNode)
          composer.parentNode.insertBefore(barra,composer);
        else (document.body||document.documentElement).appendChild(barra);
      }
      if(txt){barra.textContent='🎙 '+txt;barra.classList.add('show');}
      else{barra.textContent='';barra.classList.remove('show');}
    });
  }
  window.__zeusFixTranscricaoAoVivo=barraTranscricao;
  function mostrarInterim(txt){
    txt=limparTranscricaoFix(String(txt||'').trim());
    if(!txt)return;
    /* Escutando sem palavra ainda: barra embaixo mostra que ligou. */
    barraTranscricao(txt==='…'?'ouvindo você… pode falar':txt);
    seguro('interim',function(){
      var chat=document.getElementById('chat'); if(!chat)return;
      if(!interimEl){
        interimEl=document.createElement('div');
        interimEl.className='msg me interim'; interimEl.id='zeusInterim';
        chat.appendChild(interimEl);
      }
      interimEl.textContent='🎙 '+txt;
      chat.scrollTop=chat.scrollHeight;
    });
  }
  function limparInterim(){
    barraTranscricao('');
    seguro('interim-limpar',function(){
      if(interimEl){interimEl.remove();interimEl=null;}
    });
  }
  window.__zeusFixInterim=mostrarInterim;
  function marcarBotoes(){
    seguro('marcar',function(){
      var p=document.getElementById('phoneBtn');
      if(p)p.setAttribute('aria-pressed',auto?'true':'false');
      var m=document.getElementById('micBtn');
      if(m){m.classList.toggle('on',gravando);
            m.setAttribute('aria-pressed',gravando?'true':'false');}
      var ph=document.getElementById('phone');
      if(ph){ph.classList.toggle('auto',auto);
             ph.classList.toggle('listening',gravando);
        var mn=document.getElementById('minimizeBtn');
        if(mn)mn.setAttribute('aria-pressed',ph.classList.contains&&ph.classList.contains('minimized')?'true':'false');}
      /* Danilo 30/12: botao do meio da pilula e MUDO, nao expandir.
         Icone de microfone (cortado quando mudo) + nome exato. */
      var ex=document.getElementById('expandBtn');
      if(ex){
        var micSvg='<svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 2a3 3 0 0 0-3 3v7a3 3 0 0 0 6 0V5a3 3 0 0 0-3-3z"/><path d="M19 10v2a7 7 0 0 1-14 0v-2"/><line x1="12" y1="19" x2="12" y2="22"/>'+(micMudo?'<line x1="3" y1="3" x2="21" y2="21"/>':'')+'</svg>';
        if(ex.dataset.zeusMudoIcone!==(micMudo?'1':'0')){
          ex.innerHTML=micSvg; ex.dataset.zeusMudoIcone=micMudo?'1':'0';}
        ex.classList.toggle('mudo',!!micMudo);
        ex.setAttribute('aria-pressed',micMudo?'true':'false');
        var rotulo=micMudo?'Mudo ativo — Zeus não está escutando. Apertar para voltar a escutar':'Mudo — Zeus para de escutar';
        ex.setAttribute('aria-label',rotulo); ex.setAttribute('title',rotulo);}
    });
  }
  var repareoTentado=false;
  function reparearUmaVez(){
    /* Streamlit: token curto sem codigo; reparear desligava a escuta
       (403 /saude e /stt, Danilo 20:47). Nunca reparear nesse modo. */
    if(modoStreamlit())return;
    if(repareoTentado)return; repareoTentado=true;
    try{localStorage.removeItem('zeusAppToken');}catch(e){}
    var eraAuto=auto; pararEscuta();
    /* Sem codigo (Danilo 30/12): escuta nativa do aparelho assume. */
    try{emergenciaNativa();}catch(e){}
    repareoTentado=false;
  }
  window.__zeusFixReparear=reparearUmaVez;
  function transcrever(blob,final){
    /* v104 TRAVA (tela parada): o fetch do /stt nao tinha prazo. Rede
       pendurada = sttEmVoo true para sempre e nenhuma fala nova entra.
       Agora tem prazo por etapa e a falha volta como texto vazio. */
    var iid=final?zeusResetInteractionId():zeusInteractionId();
    var ctrl=(typeof AbortController!=='undefined')?new AbortController():null;
    var to=ctrl?setTimeout(function(){try{ctrl.abort();}catch(e){}},final?15000:7000):null;
    return fetch(url()+'/stt',{method:'POST',
      headers:{'Content-Type':blob.type||'audio/mp4','X-Zeus-Token':token(),
        'X-Zeus-STT-Final':final?'1':'0','X-Zeus-Interaction-Id':iid},
      signal:ctrl?ctrl.signal:undefined,
      body:blob})
      .then(function(r){if(to)clearTimeout(to);
        if(r.status===429){window.__zeusFixSttErro='429 limite (silencioso)';return {texto:''};}
        if(r.status===429){telemetria('conversa_429_v159');return {erro429:true};}
        if(r.status===403){window.__zeusFixSttErro='403 token invalido';reparearUmaVez();return null;}
        if(!r.ok)return r.json().catch(function(){return null;}).then(function(d){
          window.__zeusFixSttErro='stt '+r.status+' '+String((d&&d.detalhe)||'').slice(0,90);
          return null;});
        return r.json();
      })
      .then(function(d){if(d&&d.texto!==undefined)window.__zeusFixSttErro='';
        return (d&&d.texto||'').trim();})
      .catch(function(e){if(to)clearTimeout(to);window.__zeusFixSttErro='rede '+(e&&e.message||e);return '';});
  }
  window.__zeusFixTranscrever=transcrever;
  /* v19: WAV PCM 16kHz mono codificado na pagina. O MediaRecorder do
     WKWebView entrega MP4 fragmentado (moov no fim, pedacos de 1,4s)
     que o Groq recusava/devolvia vazio: bolha so '...', sem palavras.
     WAV cru e aceito sempre, sem codec/container no caminho. */
  function codificarWav(amostras,taxaOrigem){
    var taxa=16000, razao=(taxaOrigem||48000)/taxa;
    var n=Math.max(1,Math.floor(amostras.length/razao));
    var buf=new ArrayBuffer(44+n*2), v=new DataView(buf);
    function txt(off,str){for(var i=0;i<str.length;i++)v.setUint8(off+i,str.charCodeAt(i));}
    txt(0,'RIFF');v.setUint32(4,36+n*2,true);txt(8,'WAVE');txt(12,'fmt ');
    v.setUint32(16,16,true);v.setUint16(20,1,true);v.setUint16(22,1,true);
    v.setUint32(24,taxa,true);v.setUint32(28,taxa*2,true);
    v.setUint16(32,2,true);v.setUint16(34,16,true);txt(36,'data');
    v.setUint32(40,n*2,true);
    /* v27 1 passagem so (antes: scan de pico + downsample = 2 voltas
       no buffer inteiro na thread principal, agarrando a tela).
       Ganho fixo seguro com teto: voz baixa sobe, voz alta nao estoura. */
    for(var i=0;i<n;i++){
      var ini=Math.floor(i*razao), fim=Math.max(ini+1,Math.floor((i+1)*razao));
      var soma=0,c=0;for(var j=ini;j<fim&&j<amostras.length;j++){soma+=amostras[j];c++;}
      var x=(c?soma/c:0)*2.2; x=Math.max(-0.92,Math.min(0.92,x));
      v.setInt16(44+i*2,x<0?x*32768:x*32767,true);
    }
    return new Blob([buf],{type:'audio/wav'});
  }
  window.__zeusFixCodificarWav=codificarWav;
  /* v11: nativo so manda transcricao FINAL (aoOuvir apos wake+1,6s de
     silencio); parcial nao existe no protocolo instalado. Interim
     aparece NA HORA ao tocar (bolha ouvindo animada) e o final troca
     pela fala. 'ouvir' nativo e TOGGLE (alternar): rastrear estado,
     senao toque com escuta ja ligada DESLIGA e ele fica surdo. */
  var nativoOuvindo=false, interimTimer=null;
  function postNativo(){
    seguro('post-nativo',function(){
      var h=window.webkit&&window.webkit.messageHandlers&&window.webkit.messageHandlers.zeus;
      if(h)h.postMessage({acao:'ouvir',texto:''});
    });
  }
  function interimOuvindo(){ mostrarInterim('…'); } /* v15 bolha so transcricao */
  function emergenciaNativa(){
    status('ouvindo você… pode falar');
    if(!nativoOuvindo){postNativo();nativoOuvindo=true;}
    interimOuvindo();
  }
  function pararNativo(){
    if(nativoOuvindo){postNativo();nativoOuvindo=false;}
    if(interimTimer){clearInterval(interimTimer);interimTimer=null;}
    limparInterim();
  }
  window.__zeusFixNativoOuvindo=function(){return nativoOuvindo;};
  /* Uma sessao de escuta: pedacos de ate 3s transcritos ao vivo pro
     textinho; silencio de 1,5s depois de ouvir fecha a fala e roteia.
     No auto, depois da resposta volta a ouvir (e vigia barge-in
     enquanto o Zeus fala). */
  var pararSessaoAtual=null;
  /* v22: captura PCM crua (ScriptProcessor) -> WAV 16kHz -> /stt.
     MediaRecorder do WKWebView (v20/v21) entregava pedaco que voltava
     vazio/erro e o erro era engolido: bolha '...' eterna mesmo apos
     Allow no mic (16:02) com Spotify/token vivos. Amostra real nao
     tem container/codec no caminho e o nivel vem da propria amostra.
     Diagnostico temporario na bolha: erro do /stt ou nivel do som
     quando a transcricao volta vazia (som 0% = mic mudo; som alto +
     vazia = servidor/Groq). */
  var _erroMicTs=0;
  function erroMicrofone(){
    /* Erro de mic vira status discreto, nunca bolha repetida
       (Danilo 20:55: bolha duplicada apos mudo/desmudo). */
    var agora=Date.now(); if(agora-_erroMicTs<8000)return; _erroMicTs=agora;
    limparInterim();
    status('microfone não abriu — toca no telefoninho e permite o microfone');
  }
  window.__zeusFixErroMicrofone=erroMicrofone;
  function sessaoEscutaPcm(){
    if(micMudo||gravando)return;
    if(!(navigator.mediaDevices&&navigator.mediaDevices.getUserMedia)){
      gravando=false; marcarBotoes();
      erroMicrofone();
      return;
    }
    gravando=true; marcarBotoes(); status('ouvindo você… pode falar');
    mostrarInterim('…');
    navigator.mediaDevices.getUserMedia({audio:{echoCancellation:true,noiseSuppression:true,autoGainControl:true}})
    .then(function(stream){
      streamAtual=stream;
      try{var tr=stream.getAudioTracks&&stream.getAudioTracks()[0];
        if(tr&&tr.applyConstraints)tr.applyConstraints({noiseSuppression:true,echoCancellation:true,autoGainControl:true});}catch(e){}
      var ctx=null;
      try{ctx=new (window.AudioContext||window.webkitAudioContext)();}catch(e){}
      if(!ctx||!ctx.createMediaStreamSource||!ctx.createScriptProcessor){
        seguro('pcm-sem-ctx',function(){stream.getTracks().forEach(function(t){t.stop();});});
        gravando=false; streamAtual=null; marcarBotoes();
        erroMicrofone();
        return;
      }
      if(ctx.resume)ctx.resume(); ultimaAtividadeEscuta=Date.now();
      try{var _tr0=stream.getAudioTracks()[0]; if(_tr0)_tr0.onended=function(){if(auto&&gravando){gravando=false;pararSessaoAtual=null;setTimeout(function(){if(auto)sessaoEscuta();},400);}};}catch(e){}
      var taxa=ctx.sampleRate||48000;
      /* v23: transcreve a FALA INTEIRA acumulada (nao pedacos de 1,4s
         cortados no meio da palavra, que voltavam tortos/islandeses),
         substituindo o interim; fechamento por silencio adaptativo
         ao ruido do ambiente + transcricao estavel. */
      var nivel=0, piso=0.004, falandoAgora=false, ultimoSom=0, inicioFala=0;
      var altoDesde=0, fila=Promise.resolve(), fechando=false, timer=null, seqStt=0, parcialTs=0, sttEmVoo=false;
      var buffer=[], bufferAmostras=0, preRoll=[], ultimoEnvio=0, amostrasEnviadas=0;
      var ultimaMudancaTexto=0;
      var src=ctx.createMediaStreamSource(stream);
      var proc=ctx.createScriptProcessor(4096,1,1);
      var mudo=ctx.createGain(); mudo.gain.value=0;
      proc.onaudioprocess=function(ev){
        if(!gravando)return; ultimaAtividadeEscuta=Date.now();
        var d=ev.inputBuffer.getChannelData(0);
        var soma=0; for(var i=0;i<d.length;i++)soma+=d[i]*d[i];
        nivel=Math.sqrt(soma/d.length);
        /* v31: durante a fala do Zeus o preRoll continua gravando p/
           o inicio da voz do Danilo nao ser cortado no barge-in;
           eco so entra no buffer se o gate de nivel disparar */
        if(falandoAgora&&!falando()){buffer.push(new Float32Array(d));bufferAmostras+=d.length;}
        else{preRoll.push(new Float32Array(d));
          while(preRoll.length>5)preRoll.shift();}
      };
      src.connect(proc); proc.connect(mudo); mudo.connect(ctx.destination);
      function encerrarSessao(){
        if(timer){clearInterval(timer);timer=null;}
        gravando=false; streamAtual=null; pararSessaoAtual=null; marcarBotoes();
        seguro('pcm-parar',function(){proc.onaudioprocess=null;proc.disconnect();src.disconnect();mudo.disconnect();});
        seguro('parar-stream',function(){stream.getTracks().forEach(function(t){t.stop();});});
        if(ctx.close)try{ctx.close();}catch(e){}
      }
      pararSessaoAtual=encerrarSessao;
      function limparFala(){
        buffer=[];bufferAmostras=0;amostrasEnviadas=0;parcial='';
        falandoAgora=false;inicioFala=0;ultimoSom=0;ultimaMudancaTexto=0;
        utteranceAtiva=false;
      }
      function fecharFala(){
        var texto=parcial.trim();
        limparFala(); limparInterim();
        if(texto){window.__zeusUltimaFalaTs=Date.now();status('entendendo…');rotear(texto);}
        else if(!auto)bolha('zeus','Nao consegui transcrever agora, Danilo. Fala de novo ou escreve aqui embaixo.');
        if(auto){status('ouvindo você… pode falar');mostrarInterim('…');}
        else{encerrarSessao();status('te esperando');}
      }
      function transcreverBuffer(final){
        if(!bufferAmostras||bufferAmostras===amostrasEnviadas)return fila;
        if(sttEmVoo&&!final)return fila; /* v26 uma por vez, sem martelar Groq */
        /* v27 encode leve: interim manda no maximo os ultimos 8s
           (encode/upload menores = menos travamento na thread). */
        var teto=final?bufferAmostras:Math.min(bufferAmostras,taxa*4); /* v28 interim 125KB, nao 250KB */
        var total=teto, amostras=new Float32Array(total), off=0, pular=bufferAmostras-teto;
        buffer.forEach(function(p){
          if(pular>=p.length){pular-=p.length;return;}
          var parte=pular?p.subarray(pular):p; pular=0;
          amostras.set(parte,off);off+=parte.length;});
        amostrasEnviadas=bufferAmostras; ultimoEnvio=Date.now();
        var blob=codificarWav(amostras,taxa);
        var minhaSeq=++seqStt;
        sttEmVoo=true;
        fila=transcrever(blob,final).then(function(txt){sttEmVoo=false;
            if(minhaSeq<seqStt)return; /* v24: so a transcricao mais nova vale */
            txt=(txt||'').trim();
            var norm=semAcento(txt).replace(/[^a-z ]/g,'').trim();
            if(norm==='zeus danilo spotify amado batista ipatinga'
               ||norm.indexOf('transcreva em portugues')===0)txt='';
            if(txt&&txt!==parcial){
              parcial=txt; ultimaMudancaTexto=Date.now();
              mostrarInterim(parcial+' …');
            } /* v26: erro de STT nunca na bolha, so diagnostico */
            if(txt)parcialTs=Date.now();
        });
        return fila;
      }
      timer=setInterval(function(){
        if(!gravando){clearInterval(timer);timer=null;return;} ultimaAtividadeEscuta=Date.now(); if(ctx.state==='suspended'&&ctx.resume)ctx.resume();
        var agora=Date.now();
        if(falandoAudivel()&&auto){ /* v62 nivel so cala som real, nao fetch */
          if(nivel>0.028) /* v34 barge-in imediato */{if(!altoDesde)altoDesde=agora;
            if(agora-altoDesde>60){calarTudo();mostrarInterim('…');altoDesde=0;falandoAgora=true;utteranceAtiva=true;inicioFala=agora;ultimoSom=agora;buffer=preRoll.slice();bufferAmostras=0;buffer.forEach(function(p){bufferAmostras+=p.length;});preRoll=[];
              status('ouvindo você… pode falar');}}
          else altoDesde=0;
          return;
        }
        var limiarFala=Math.max(0.010,piso*2.6); /* v30 voz longe sem cortar */
        var limiarSilencio=Math.max(0.007,piso*1.7);
        if(!falandoAgora){
          piso=piso*0.92+Math.min(nivel,0.02)*0.08;
          if(nivel>limiarFala){
            falandoAgora=true; utteranceAtiva=true; inicioFala=agora; ultimoSom=agora;
            buffer=preRoll.slice(); bufferAmostras=0;
            buffer.forEach(function(p){bufferAmostras+=p.length;});
            preRoll=[];
          }
          return;
        }
        if(nivel>limiarSilencio)ultimoSom=agora;
        /* v27 palavras quase em tempo real: 1o interim com 0,7s de fala,
           depois a cada 800ms SO se entrou fala nova (>=0,4s) e sem
           chamada em voo; 429 recente = respiro de 2,5s (anti-429 v26). */
        var respiro429=(window.__zeusFixSttErro==='429 limite (silencioso)')?2500:600;
        if(!sttEmVoo&&agora-ultimoEnvio>respiro429
           &&bufferAmostras>taxa*0.5
           &&bufferAmostras-amostrasEnviadas>taxa*0.3)transcreverBuffer(false);
        var silencio=ultimoSom&&agora-ultimoSom>450;
        var estavel=parcial&&ultimaMudancaTexto&&agora-ultimaMudancaTexto>900
          &&agora-inicioFala>2500;
        var longa=inicioFala&&agora-inicioFala>18000;
        if((silencio||estavel||longa)&&!fechando){
          fechando=true;
          var fresco=parcial&&parcialTs&&agora-parcialTs<1500
            &&amostrasEnviadas>=bufferAmostras-taxa*0.4;
          (fresco?Promise.resolve():transcreverBuffer(true)).then(function(){
            fechando=false;
            if(gravando)fecharFala();
          });
        }
      },50); /* v31 timer 50ms: barge-in sem esperar 80ms */
    })
    .catch(function(e){
      /* v27: 1 retry com pedido simples; NUNCA cai pro nativo sozinho
         (nativo fala com a voz do iOS = segunda voz + wake lento). */
      window.__zeusFixSttErro='microfone '+String((e&&e.name)||(e&&e.message)||e);
      if(e&&(e.name==='NotAllowedError'||e.name==='SecurityError')){
        /* v175: permissao negada nao pede de novo na mesma sessao
           (era o Permitir em loop); limpa o SemSR p/ o proximo toque
           no telefoninho voltar ao SpeechRecognition de antes. */
        window.__zeusFixSemSR=false; sessaoEscuta._retrySimples=false;
        gravando=false; marcarBotoes(); limparInterim(); erroMicrofone();
        return;
      }
      if(!sessaoEscuta._retrySimples){
        sessaoEscuta._retrySimples=true; gravando=false;
        navigator.mediaDevices.getUserMedia({audio:true})
          .then(function(s){seguro('retry-mic',function(){s.getTracks().forEach(function(t){t.stop();});});
            sessaoEscuta._retrySimples=false; sessaoEscuta();})
          .catch(function(){sessaoEscuta._retrySimples=false;gravando=false;marcarBotoes();
            limparInterim();
            erroMicrofone();});
        return;
      }
      sessaoEscuta._retrySimples=false;
      gravando=false; marcarBotoes(); limparInterim();
      erroMicrofone();
    });
  }
  /* v28 IGUAL A PREVIA APROVADA (space zeus-novo-previa, teste item 1):
     ela ouvia com SpeechRecognition do aparelho, interimResults=true,
     continuous=true, lang pt-BR: palavra aparece embaixo NA HORA, sem
     upload nenhum. O caminho PCM->Groq (upload 125-250KB por interim)
     era o agarrado. Agora: SR primeiro; se o WKWebView barrar
     (service-not-allowed/audio-capture/not-allowed sem nunca ouvir),
     cai pro PCM/Groq que ja funciona. Uma voz so continua: SR so ouve. */

  /* v33 BARGE-IN PCM PARALELO (teste Danilo v32: nao parava igual
     Muse): no WKWebView o SpeechRecognition NAO entrega interim
     enquanto o TTS toca (sessao playback/eco suprimido), entao o
     barge-in por interim da v31 nunca disparava. Mic PCM de nivel
     fica aberto em paralelo durante toda a escuta auto; falando()
     + nivel acima do eco sustentado 120ms = cala <300ms, sem
     depender de transcricao. Eco: limiar adaptativo sobre o nivel
     do proprio TTS nos primeiros 800ms (max 0.040, eco*2.2). */
  var bargeStream=null, bargeCtx=null, bargeProc=null, bargeAltoDesde=0, bargeEco=0, bargeEcoAte=0;
  function pararBargePcm(){
    if(bargeProc)seguro('barge-parar',function(){bargeProc.onaudioprocess=null;bargeProc.disconnect();});
    if(bargeStream)seguro('barge-stream',function(){bargeStream.getTracks().forEach(function(t){t.stop();});});
    if(bargeCtx&&bargeCtx.close)try{bargeCtx.close();}catch(e){}
    bargeStream=null;bargeCtx=null;bargeProc=null;bargeAltoDesde=0;
  }
  function iniciarBargePcm(){
    if(bargeStream||!auto||micMudo)return;
    if(!(navigator.mediaDevices&&navigator.mediaDevices.getUserMedia))return;
    /* Hefesto mic2 v175 (Danilo 01/01: 'pedindo github, antes nao
       era isso; Permitir nao funcionou'): o barge PCM chamava
       getUserMedia EM PARALELO com o SpeechRecognition. Era esse
       pedido que mostrava 'danilo0071.github.io deseja acesso ao
       microfone' (origem da pagina) e os dois brigavam pelo mic
       no iPhone: Permitir nao destravava a escuta. Volta ao caminho
       de antes: SR escuta sozinho, sem getUserMedia. Barge de nivel
       so abre se a permissao JA estiver concedida (nunca pede);
       barge-in por interim do SR continua valendo. */
    if(!(navigator.permissions&&navigator.permissions.query))return;
    navigator.permissions.query({name:'microphone'}).then(function(st){
      if(!st||st.state!=='granted'||bargeStream||!auto||micMudo)return;
      abrirBargePcm();
    }).catch(function(){});
  }
  function abrirBargePcm(){
    navigator.mediaDevices.getUserMedia({audio:{echoCancellation:true,noiseSuppression:true,autoGainControl:true}})
    .then(function(stream){
      if(!auto){seguro('barge-descartar',function(){stream.getTracks().forEach(function(t){t.stop();});});return;}
      bargeStream=stream;
      var ctx=null; try{ctx=new (window.AudioContext||window.webkitAudioContext)();}catch(e){}
      if(!ctx||!ctx.createMediaStreamSource||!ctx.createScriptProcessor){pararBargePcm();return;}
      bargeCtx=ctx; if(ctx.resume)ctx.resume();
      var src=ctx.createMediaStreamSource(stream);
      var proc=ctx.createScriptProcessor(2048,1,1); bargeProc=proc;
      var mudo=ctx.createGain(); mudo.gain.value=0;
      proc.onaudioprocess=function(ev){
        if(!auto)return;
        var d=ev.inputBuffer.getChannelData(0), soma=0;
        for(var i=0;i<d.length;i++)soma+=d[i]*d[i];
        var nivel=Math.sqrt(soma/d.length), agora=Date.now();
        if(!falandoAudivel()){bargeAltoDesde=0;bargeEco=0;bargeEcoAte=0;return;} /* v62 musica/ambiente nao mata fala baixando */
        if(!bargeEcoAte){bargeEcoAte=agora+400;bargeEco=nivel;}
        else if(agora<bargeEcoAte){bargeEco=Math.max(bargeEco,nivel);return;}
        var limiar=Math.max(0.025,bargeEco*1.8); /* v34 cala na hora */
        if(nivel>limiar){
          if(!bargeAltoDesde)bargeAltoDesde=agora;
          if(agora-bargeAltoDesde>=60){
            bargeAltoDesde=0;bargeEcoAte=0;
            calarTudo(); status('ouvindo você… pode falar'); mostrarInterim('…');
            try{if(navigator.audioSession)navigator.audioSession.type='play-and-record';}catch(e){}
          }
        }else bargeAltoDesde=0;
      };
      src.connect(proc); proc.connect(mudo); mudo.connect(ctx.destination);
    }).catch(function(){});
  }
  window.__zeusFixBargePcm=function(){return !!bargeStream;};
  var srRec=null, srFuncionou=false;
  function sessaoEscuta(){
    if(micMudo)return; /* v74 mudo: nao escuta nem transcreve */
    var SR=window.SpeechRecognition||window.webkitSpeechRecognition;
    if(!SR||window.__zeusFixSemSR){sessaoEscutaPcm();return;}
    if(gravando)return;
    gravando=true; marcarBotoes(); status('ouvindo você… pode falar');
    mostrarInterim('…'); iniciarBargePcm(); /* v33 nivel paralelo */
    var rec;
    try{rec=new SR();}catch(e){gravando=false;window.__zeusFixSemSR=true;sessaoEscutaPcm();return;}
    srRec=rec;
    rec.lang='pt-BR'; rec.interimResults=true;
    rec.maxAlternatives=3; rec.continuous=true;
    var ultimoFinal='', ultimoFinalTs=0, srTeveResultado=false; srComecou=false; ultimaAtividadeEscuta=Date.now();
    rec.onstart=function(){srComecou=true;ultimaAtividadeEscuta=Date.now();telemetria('sr_start');};
    rec.onresult=function(ev){
      srFuncionou=true;srTeveResultado=true;ultimaAtividadeEscuta=Date.now();telemetria('sr_result');
      var interim='';
      for(var i=ev.resultIndex;i<ev.results.length;i++){
        var res=ev.results[i];
        if(!res.isFinal){interim+=res[0].transcript;continue;}
        var txt=limparTranscricaoFix((res[0].transcript||'').trim());
        if(!txt)continue;
        if(falando()){ /* eco da voz dele ou Danilo por cima */
          if(ehEco(txt))continue; /* v31 eco nao cala nem vira comando */
          calarTudo();
        }
        var agora=Date.now();
        if(txt===ultimoFinal&&agora-ultimoFinalTs<4000)continue;
        ultimoFinal=txt; ultimoFinalTs=agora; window.__zeusUltimaFalaTs=agora;
        limparInterim(); status('entendendo…'); rotear(txt);
        if(auto)mostrarInterim('…');
        else{pararEscutaSR();}
      }
      interim=limparTranscricaoFix(interim.trim());
      /* v31 BARGE-IN igual Muse: interim (nao so o final) com palavra
         que nao e eco cala o Zeus NA HORA e transcreve embaixo ao vivo.
         Antes interim era suprimido falando() e ele so calava no final. */
      if(interim&&falando()&&semAcento(interim).length>=2&&!ehEco(interim)){
        calarTudo(); status('ouvindo você… pode falar');
      }
      if(interim&&!falando())mostrarInterim(interim+' …');
    };
    rec.onerror=function(ev){
      window.__zeusFixSttErro='sr '+(ev&&ev.error||''); telemetria('sr_erro',(ev&&ev.error)||'');
      if(ev&&/service-not-allowed|audio-capture|not-allowed|language-not-supported/.test(ev.error||'')){
        window.__zeusFixSemSR=true; gravando=false; srRec=null;
        sessaoEscutaPcm(); return;
      }
      /* no-speech/aborted: sessao continua ou onend religa se auto */
    };
    rec.onend=function(){
      if(srRec===rec)srRec=null;
      if(gravando&&auto&&!window.__zeusFixSemSR){
        gravando=false; setTimeout(function(){if(auto)sessaoEscuta();},250);
      }else if(gravando&&!auto){gravando=false;marcarBotoes();}
    };
    setTimeout(function(){ /* Hefesto mic v174 CAUSA: watchdog matava SR
       vivo so porque Danilo nao falou em 4s, marcava SemSR p/ sempre e
       caia no PCM que pode falhar no iframe = surdo. So cai se SR
       NUNCA comecou (onstart nao disparou). */
      if(gravando&&srRec===rec&&!srComecou&&!srTeveResultado){
        telemetria('sr_sem_start_pcm'); window.__zeusFixSemSR=true;
        gravando=false; pararEscutaSR(); sessaoEscutaPcm();}
    },4000);
    try{rec.start();}catch(e){
      gravando=false; srRec=null;
      if(!srFuncionou){window.__zeusFixSemSR=true;sessaoEscutaPcm();}
    }
  }
  function pararEscutaSR(){
    if(srRec){var r=srRec;srRec=null;try{r.onend=null;if(r.abort)r.abort();else r.stop();}catch(e){}}
  }
  window.__zeusFixSR=function(){return {funcionou:srFuncionou,semSR:!!window.__zeusFixSemSR};};
  function pararEscuta(){
    pararBargePcm(); pararEscutaSR();
    auto=false; utteranceAtiva=false; parcial='';
    pararNativo();
    if(pararSessaoAtual)pararSessaoAtual();
    if(rec&&rec.state!=='inactive')try{rec.stop();}catch(e){}
    gravando=false; limparInterim(); marcarBotoes(); status('te esperando');
  }
  /* Token velho no aparelho nao pode pular a caixinha: valida no
     servidor antes de escutar; invalido limpa e pede codigo novo. */
  function validarToken(){
    if(modoStreamlit())return Promise.resolve(true);
    if(!pareado())return Promise.resolve(false);
    return fetch(url()+'/saude',{headers:{'X-Zeus-Token':token()}})
      .then(function(r){
        if(r.ok)return true;
        if(r.status===403)reparearUmaVez();
        return false;
      })
      .catch(function(){return false;});
  }
  window.__zeusFixValidarToken=validarToken;
  seguro('validar-ao-abrir',function(){setTimeout(function(){
    validarToken().then(function(ok){
      if(ok&&comandoPendenteSlack){var c=comandoPendenteSlack;guardarSlackPendente('');executarSlack(c);}
      else if(!pareado()&&comandoPendenteSlack)pedirPareamento();
    });
  },800);}); /* v43 + v50 pendente Slack executa/abre pareamento ao abrir */
  function temPonteNativa(){
    try{return !!(window.webkit&&window.webkit.messageHandlers&&window.webkit.messageHandlers.zeus);}catch(e){return false;}
  }
  window.__zeusFixTemPonteNativa=temPonteNativa;
  function tocarTelefone(){
    micMudo=false; /* tocar pra conversar desmuta */
    /* v53 RAIZ v52: desbloquear e depois calarTudo desfazia o destrave
       (pause/remove src/cancel do prime) dentro do mesmo gesto. */
    calarTudo(); liberarAudio(); desbloquearPlayer(); telemetria('toque_telefone');
    if(auto&&falando()){status('ouvindo você… pode falar');
      if(!escutaViva()){gravando=false;sessaoEscuta();}return;} /* barge-in pelo toque */
    if(auto&&escutaViva()){pararEscuta();return;}
    if(auto&&!escutaViva()){gravando=false;marcarBotoes();sessaoEscuta();return;} /* sessao morta: religa, nao desliga */
    if(!pareado()){pedirPareamento().then(function(ok){
      if(ok){auto=true;marcarBotoes();sessaoEscuta();}});return;}
    auto=true; marcarBotoes(); sessaoEscuta(); validarToken();
  }
  function tocarMic(){micMudo=false;calarTudo(); liberarAudio(); desbloquearPlayer(); telemetria('toque_mic'); /* v53 cala antes de destravar */
    /* v73 mic liga E desliga com estado visivel: gravando (auto ou nao)
       tocou de novo = para na hora; antes, com auto ligado, sessaoEscuta
       retornava calada e o botao parecia morto no aparelho. */
    if(gravando&&escutaViva()){pararEscuta();status('microfone desligado');return;}
    if(gravando&&!escutaViva()){gravando=false;pararEscutaSR();pararBargePcm();} /* morta: toque religa */
    if(!pareado()){pedirPareamento().then(function(ok){if(ok){auto=false;sessaoEscuta();marcarBotoes();}});return;}
    auto=false; sessaoEscuta(); marcarBotoes(); validarToken();
  }
  /* v73 expandir/minimizar: dono e o fix, igual ao telefoninho.
     CAUSA EXATA (print 14:37 selo v72): expandBtn/minimizeBtn so
     tinham handler 'click' da previa, sem captura/touchend do fix;
     no WKWebView do aparelho o toque nao virava acao visivel, e o
     mic nao desligava. Telefoninho funcionava porque o fix e dono
     dele em captura click+touchend. Agora os quatro sao do fix. */
  /* v74 (Danilo 14:47): botao abaixo do microfone = MUTE dele,
     igual a Muse: Zeus continua falando, mas nao escuta nem
     transcreve ele. Toque de novo volta a escutar. Expandir tela
     cheia foi pro toque no avatar (funcao nao se perde). */
  function tocarMudo(){
    telemetria('toque_mudo');
    micMudo=!micMudo;
    if(micMudo){
      calarTudo(); /* Iris v134 mudo cala a fala na hora, nao so escuta */
      autoAntesMudo=auto;
      pararBargePcm(); pararEscutaSR(); pararNativo();
      if(pararSessaoAtual)pararSessaoAtual();
      if(rec&&rec.state!=='inactive')try{rec.stop();}catch(e){}
      gravando=false; utteranceAtiva=false; parcial=''; limparInterim();
      marcarBotoes(); status('mudo — Zeus não está escutando');
    }else{
      marcarBotoes(); status(autoAntesMudo?'ouvindo você… pode falar':'te esperando');
      if(autoAntesMudo){auto=true;sessaoEscuta();}
    }
  }
  function tocarExpandir(){
    telemetria('toque_avatar_expandir');
    var ph=document.getElementById('phone'); if(!ph||!ph.classList)return;
    var on=ph.classList.toggle('expanded');
    status(on?'Zeus em tela cheia':'te esperando');
  }
  function tocarMinimizar(){
    telemetria('toque_minimizar');
    var ph=document.getElementById('phone'); if(!ph||!ph.classList)return;
    ph.classList.add('minimized'); marcarBotoes();
    status('só o bonequinho flutuando — toca nele pra voltar');
  }
  function tocarPipVoltar(){
    telemetria('toque_pip_voltar');
    var ph=document.getElementById('phone'); if(!ph||!ph.classList)return;
    ph.classList.remove('minimized'); marcarBotoes(); status('te esperando');
  }
  window.__zeusFixCapsula={expandir:tocarExpandir,mudo:tocarMudo,minimizar:tocarMinimizar,voltar:tocarPipVoltar,mic:tocarMic,telefone:tocarTelefone};
  seguro('mic-volta-tela',function(){
    function religa(){if(auto&&!micMudo&&!escutaViva()){gravando=false;sessaoEscuta();}}
    document.addEventListener('visibilitychange',function(){if(!document.hidden)setTimeout(religa,300);});
    window.addEventListener('pageshow',function(){setTimeout(religa,300);});
    window.addEventListener('focus',function(){setTimeout(religa,300);});
  });
  seguro('toques',function(){
    marcarBotoes(); /* icone/nome de mudo desde a abertura, sem expandir */
    var ultimos={};
    function dono(chave){
      var agora=Date.now();
      if(agora-(ultimos[chave]||0)<450)return true; /* touchend+click = um toque, por botao */
      ultimos[chave]=agora; return false;
    }
    [['phoneBtn',tocarTelefone],['pipPhoneBtn',tocarTelefone],['micBtn',tocarMic],
     ['expandBtn',tocarMudo],['minimizeBtn',tocarMinimizar]]
    .forEach(function(par){
      var b=document.getElementById(par[0]); if(!b)return;
      ['click','touchend'].forEach(function(tipo){
        b.addEventListener(tipo,function(ev){
          ev.preventDefault();ev.stopPropagation();ev.stopImmediatePropagation();
          if(!dono(par[0]))par[1]();
        },true);
      });
    });
    /* bonequinho flutuando: toque curto volta, arrastar move (previa) */
    var pipInicio=null;
    var pipCard=document.getElementById('pipCard');
    if(pipCard){
      pipCard.addEventListener('pointerdown',function(ev){
        pipInicio={x:ev.clientX||0,y:ev.clientY||0};
      },true);
      ['click','touchend'].forEach(function(tipo){
        pipCard.addEventListener(tipo,function(ev){
          if(ev.target&&ev.target.closest&&ev.target.closest('#pipPhoneBtn'))return;
          var dx=pipInicio?Math.abs((ev.clientX||0)-pipInicio.x):0;
          var dy=pipInicio?Math.abs((ev.clientY||0)-pipInicio.y):0;
          if(dx>12||dy>12)return; /* foi arrasto, nao toque */
          ev.preventDefault();ev.stopPropagation();ev.stopImmediatePropagation();
          if(!dono('pipCard'))tocarPipVoltar();
        },true);
      });
    }
    var avatar=document.querySelector('.avatar-wrap');
    if(avatar&&avatar.addEventListener){
      ['click','touchend'].forEach(function(tipo){
        avatar.addEventListener(tipo,function(ev){
          ev.preventDefault();ev.stopPropagation();ev.stopImmediatePropagation();
          if(!dono('avatar'))tocarExpandir();
        },true);
      });
    }
    window.addEventListener('click',function(ev){
      seguro('clique',function(){
        var alvo=ev.target;
        if(!alvo||!alvo.closest)return;
        var mapa=[['#phoneBtn,#pipPhoneBtn','phoneBtn',tocarTelefone],
                  ['#micBtn','micBtn',tocarMic],
                  ['#expandBtn','expandBtn',tocarMudo],
                  ['#minimizeBtn','minimizeBtn',tocarMinimizar]];
        for(var i=0;i<mapa.length;i++){
          if(alvo.closest(mapa[i][0])){
            ev.preventDefault();ev.stopPropagation();ev.stopImmediatePropagation();
            if(!dono(mapa[i][1]))mapa[i][2]();
            return;
          }
        }
        if(alvo.closest('#spBtn,#spConnPlay,[data-spotify-play]')){
          ev.preventDefault();ev.stopPropagation();ev.stopImmediatePropagation();
          comandoSpotify('toca minhas curtidas no Spotify');
        }
        /* qualquer outro botao: nao toca, e da previa */
      });
    },true);
  });
  seguro('composer-tudo-roteia',function(){
    /* Escrita digitada tambem aparece embaixo ao vivo (Danilo 20:47). */
    window.addEventListener('input',function(ev){
      if(ev.target&&ev.target.id==='input')
        barraTranscricao(String(ev.target.value||'').trim());
    },true);
    window.addEventListener('submit',function(ev){
      seguro('submit',function(){
        if(!ev.target||ev.target.id!=='composer')return;
        var input=document.getElementById('input');
        var v=input?input.value.trim():'';
        if(!v)return;
        /* v71 CAUSA EXATA da falha no aparelho 14:16-14:17 (selo v70):
           este interceptador so roteava calc/Spotify/Slack e devolvia
           todo o resto pro submit da previa -> respondTo local generico
           ("Aham, to acompanhando" / "fontes nao responderam"), mesmo
           com servidor provado certo. Voz chamava rotear(), composer
           nao. Agora TODO envio do composer passa por rotear(): local
           (clima/hora) cai na previa por dentro do rotear, executavel/
           noticia vai ao servidor, erro aparece especifico. */
        void 0;
        ev.preventDefault();ev.stopPropagation();ev.stopImmediatePropagation();
        input.value=''; barraTranscricao('');
        rotear(v);
      });
    },true);
  });


  /* v24: caixa do Spotify de volta (sumiu porque so o demo da previa
     ligava o .show; o comando real bypassava). Capa/fotinha, titulo,
     volume +/- e controles chamando o servidor pareado. Sem demo. */
  var spVolumeBox=70;
  function mostrarCaixaSpotify(titulo,detalhe,capa){
    seguro('caixa-spotify',function(){
      var caixa=document.getElementById('spotifyVideo'); if(!caixa)return;
      caixa.classList.add('show');
      var visual=caixa.querySelector('.sv-visual');
      if(visual&&!document.getElementById('zeusSpCapa')){
        var img=document.createElement('img'); img.id='zeusSpCapa'; img.alt='Capa do Spotify';
        img.style.cssText='position:absolute;left:14px;top:34px;width:64px;height:64px;border-radius:12px;object-fit:cover;z-index:1;display:none;box-shadow:0 6px 18px rgba(0,0,0,.45)';
        caixa.appendChild(img);
      }
      var imgCapa=document.getElementById('zeusSpCapa');
      if(imgCapa&&capa){imgCapa.src=capa;imgCapa.style.display='block';}
      if(titulo){var t=document.getElementById('svTitle');if(t)t.textContent=titulo;}
      var faixa=document.getElementById('svTrack');
      if(faixa)faixa.textContent=(detalhe||'Spotify conectado')+' · vol '+spVolumeBox+'%';
      var barra=document.getElementById('volBar');
      if(barra)barra.style.width=spVolumeBox+'%';
      var abrir=document.getElementById('svOpen');
      if(abrir)abrir.style.display='none'; /* sem sair do Zeus */
    });
  }
  window.__zeusFixCaixaSpotify=mostrarCaixaSpotify;
  seguro('caixa-spotify-botoes',function(){
    function ligar(id,fn){
      var b=document.getElementById(id); if(!b)return;
      b.addEventListener('click',function(ev){
        ev.preventDefault();ev.stopPropagation();ev.stopImmediatePropagation();fn();
      },true);
    }
    ligar('volUp',function(){spVolumeBox=Math.min(100,spVolumeBox+10);
      mostrarCaixaSpotify(null,'Volume');comandoSpotify('aumenta o volume do Spotify');});
    ligar('volDown',function(){spVolumeBox=Math.max(0,spVolumeBox-10);
      mostrarCaixaSpotify(null,'Volume');comandoSpotify('baixa o volume do Spotify');});
    ligar('nextBtn',function(){comandoSpotify('pula pra proxima musica no Spotify');});
    ligar('prevBtn',function(){comandoSpotify('volta a musica anterior no Spotify');});
    ligar('playPauseBtn',function(){comandoSpotify('pausa o Spotify');});
    ligar('svClose',function(){
      var caixa=document.getElementById('spotifyVideo');
      if(caixa)caixa.classList.remove('show');
    });
    if(pareado())mostrarCaixaSpotify('Spotify conectado ✓','Caixa ativa');
  });

  /* Trade real: painel/snapshot.json do repo (Pages, mesma origem),
     atualiza so o texto do card a cada 30s. Nao remove elemento, nao
     toca em botao nenhum; falha de rede mantem o ultimo valor real. */
  function fmtBR(n,casas){
    var v=Number(n); if(!isFinite(v))return '--';
    return v.toLocaleString('pt-BR',{minimumFractionDigits:casas,maximumFractionDigits:casas});
  }
  function aplicarTrade(d){
    if(!d||typeof d!=='object')return false;
    var card=document.querySelector('.trade'); if(!card)return false;
    var saldo=Number(d.saldo), liq=Number(d.liquido_dia);
    var meta=Number(d.meta_dia&&d.meta_dia.meta_dia); if(!isFinite(meta)||meta<=0)meta=15;
    var pos=Array.isArray(d.posicoes)?d.posicoes:(d.posicao?[d.posicao]:[]);
    var vs=card.querySelectorAll('.trade-grid .v');
    if(vs.length>=3&&isFinite(saldo)&&isFinite(liq)){
      vs[0].innerHTML=fmtBR(saldo,2)+' <small>USDT</small>';
      vs[1].textContent=(liq>=0?'+US$ ':'-US$ ')+fmtBR(Math.abs(liq),2);
      vs[1].className='v '+(liq>=0?'up':'down');
      var falta=Math.max(0,meta-liq);
      vs[2].textContent=liq>=meta?'meta batida':'US$ '+fmtBR(falta,2);
    }
    var live=card.querySelector('.live');
    if(live)live.innerHTML='<span class="dot-live"></span> ao vivo · painel real';
    var posEl=card.querySelector('.pos');
    if(posEl){
      var txt=pos.length?pos.map(function(p){
        return String(p.simbolo||'').replace(/USDT$/,'')+' '+String(p.lado||'');
      }).join(' + ')+' · '+pos.length+' de 3 vagas':'sem posição · 0 de 3 vagas';
      var pill=pos.length?'ABERTA':'AGUARDANDO';
      posEl.innerHTML='<span><b></b></span><span class="pill"></span>';
      posEl.querySelector('b').textContent=txt;
      posEl.querySelector('.pill').textContent=pill;
    }
    window.__zeusFixTrade=d;
    return true;
  }
  window.__zeusFixAplicarTrade=aplicarTrade;
  function atualizarTrade(){
    return fetch('painel/snapshot.json?t='+Date.now(),{cache:'no-store'})
      .then(function(r){return r.ok?r.json():null;})
      .then(function(d){return aplicarTrade(d);})
      .catch(function(){return false;});
  }
  window.__zeusFixAtualizarTrade=atualizarTrade;
  /* v28 quebra de cache: versao VISIVEL na tela + se o HTML no
     servidor ja referencia versao maior que esta, recarrega uma vez
     com cache-bust. Danilo nunca testa versao velha achando que e nova
     (print 18:46: trade da previa ATOM em pagina cacheada). */
  var ZEUS_FIX_VERSAO=110; /* escuta/transcricao ao vivo + aprendizado */
  /* v85-entendimento: selo mostra tambem o cerebro de entendimento,
     que e o mesmo do bot (agentes/zeus_entendimento.py). */
  var ZEUS_ENT_VERSAO='v85-entendimento';
  window.__zeusFixVersao=ZEUS_FIX_VERSAO;
  window.__zeusEntendimentoVersao=ZEUS_ENT_VERSAO;
  seguro('versao-cache',function(){
    var selo=document.createElement('div'); selo.id='zeusVersaoSelo';
    selo.textContent='Zeus v36'; /* Danilo 30/12: selo interno so v35 */
    /* v57: selo no TOPO, visivel de verdade (Danilo 23:50 nao achou
       o selo embaixo sobre o composer). Discreto, sem cobrir botoes:
       centro-topo abaixo da barra, fundo solido, opacidade total. */
    selo.style.cssText='position:fixed;left:50%;transform:translateX(-50%);'
      +'top:calc(env(safe-area-inset-top,0px) + 6px);z-index:2147483647;'
      +'font:700 13px -apple-system,sans-serif;color:#ffd60a;opacity:1;'
      +'background:rgba(0,0,0,.85);border:1px solid rgba(255,214,10,.6);'
      +'padding:3px 12px;border-radius:999px;pointer-events:none';
    (document.body||document.documentElement).appendChild(selo);
    /* v50 RAIZ versao velha no aparelho: a conferencia antiga so
       rodava ao carregar e o sessionStorage travava a 2a tentativa;
       app retomado do fundo nunca atualizava. Agora confere ao abrir,
       ao voltar pra tela (visibility/pageshow/focus), busca o HTML
       absoluto no Pages sem cache e recarrega pra URL absoluta nova,
       no maximo 1 reload por versao a cada 10min (sem loop). */
    var verificandoVersao=false;
    function conferirHtmlVersao(html){
      var m=String(html||'').match(/zeus-app-fix\.js\?v=(\d+)/);
      if(m&&parseInt(m[1],10)>ZEUS_FIX_VERSAO){
        var chave='zeusReloadV'+m[1], ultimo=0;
        try{ultimo=parseInt(localStorage.getItem(chave)||'0',10)||0;}catch(e){}
        if(Date.now()-ultimo<600000)return;
        try{localStorage.setItem(chave,String(Date.now()));}catch(e){}
        location.replace('https://danilo0071.github.io/zeus_pwa/zeus-previa.html?cb='+Date.now());
      }
    }
    function verificarVersao(){
      if(verificandoVersao)return; verificandoVersao=true;
      fetch('https://danilo0071.github.io/zeus_pwa/zeus-previa.html?cb='+Date.now(),{cache:'no-store'})
        .then(function(r){return r.ok?r.text():'';})
        .then(conferirHtmlVersao)
        .catch(function(){
          return fetch('zeus-previa.html?cb='+Date.now(),{cache:'no-store'})
            .then(function(r){return r.ok?r.text():'';}).then(conferirHtmlVersao).catch(function(){});
        })
        .then(function(){verificandoVersao=false;});
    }
    window.__zeusFixVerificarVersao=verificarVersao;
    verificarVersao();
    seguro('versao-retorno',function(){
      if(document.addEventListener)document.addEventListener('visibilitychange',function(){if(!document.hidden)verificarVersao();});
      window.addEventListener('pageshow',verificarVersao);
      window.addEventListener('focus',verificarVersao);
    });
  });

  /* v54 avatar sincronizado (equivalente Realtime Avatar, sem API
     paga): estado ouvindo/pensando/falando no body + envelope de
     amplitude enquanto a voz sai (escala/brilho suaves no avatar).
     Nao usa MediaElementSource/Analyser: no WKWebView isso pode
     rerotear/matar o audio do TTS; envelope por relogio e seguro e
     nao mexe no player nem no Spotify. */
  /* v61 AVATAR FLUIDO da previa v35 dentro do fix real: o fix e o
     dono da voz (Donato no #vozPlayer), entao e ele quem avisa o
     avatar. Antes o mouthOn da previa nunca ligava com a voz do
     fix (boca morta) e o avatar-sync so fazia scale/brilho (zoom).
     Agora: boca em silabas (~4,6/s, onda continua da v35) nas
     camadas #imgTalk/#pipTalk que a pagina ja tem, cabelo cruzando,
     piscar com envelope, cabeca acompanhando a boca, barba/corpo/
     braco nas camadas existentes. Sem scale, sem zoom, sem tocar
     no player nem no Spotify. Camada ausente = pula, nunca quebra. */
  seguro('avatar-sync',function(){
    var st=document.createElement('style'); st.id='zeusAvatarSync';
    st.textContent='.avatar-wrap{transition:filter .12s ease;will-change:filter}'+
      'body[data-zeus-estado="ouvindo"] .avatar-wrap{filter:drop-shadow(0 0 14px rgba(90,160,255,.55))}'+
      'body[data-zeus-estado="pensando"] .avatar-wrap{filter:drop-shadow(0 0 14px rgba(255,190,80,.5))}'+
      'body[data-zeus-estado="falando"] .avatar-wrap{filter:drop-shadow(0 0 18px rgba(255,120,60,.65))}'+
      '#imgTalk,#pipTalk,#imgBlink,#pipBlink,#imgHairA,#imgHairB,#pipHairA,#pipHairB{transition:none!important;will-change:opacity,transform}';
    (document.head||document.documentElement).appendChild(st);
    function porId(id){try{return document.getElementById(id);}catch(e){return null;}}
    function todos(sel){try{return [].slice.call(document.querySelectorAll(sel));}catch(e){return [];}}
    var mouthLevel=0,speakEnv=0,lastAt=0;
    var nextBlinkAt=Date.now()+2600+Math.random()*2600,blinkStartAt=0;
    function estadoAtual(){
      if(typeof falando==='function'&&falando())return 'falando';
      if(typeof auto!=='undefined'&&auto)return 'ouvindo';
      return 'pensando';
    }
    function tick(now,forcarFalando){
      now=(typeof now==='number')?now:Date.now();
      var dt=lastAt?Math.min(50,now-lastAt):16; lastAt=now;
      var falandoAgora=(typeof forcarFalando==='boolean')?forcarFalando:(typeof falando==='function'&&falando());
      var e=falandoAgora?'falando':estadoAtual();
      if(document.body&&document.body.dataset&&document.body.dataset.zeusEstado!==e)document.body.dataset.zeusEstado=e;
      var phone=porId('phone');
      if(phone&&phone.classList&&phone.classList.toggle)phone.classList.toggle('speaking-now',!!falandoAgora);
      speakEnv+=((falandoAgora?1:0)-speakEnv)*(1-Math.exp(-dt/(falandoAgora?95:240)));
      if(!falandoAgora&&speakEnv<0.002)speakEnv=0;
      var t=now/1000,TAU=Math.PI*2,mouthTarget=0;
      if(falandoAgora){
        var sil=Math.pow(0.5+0.5*Math.sin(t*TAU*4.6+Math.sin(t*TAU*1.35)*1.6),1.35);
        var respiro=0.35+0.65*Math.pow(0.5+0.5*Math.sin(t*TAU/3.1+0.8),0.7);
        mouthTarget=(0.12+0.88*sil)*respiro;
      }
      mouthLevel+=(mouthTarget-mouthLevel)*(1-Math.exp(-dt/(mouthTarget>mouthLevel?30:52)));
      if(!falandoAgora&&mouthLevel<0.012)mouthLevel=0;
      ['imgTalk','pipTalk'].forEach(function(id){var el=porId(id);if(el&&el.style)el.style.opacity=mouthLevel.toFixed(3);});
      if(!blinkStartAt&&now>=nextBlinkAt)blinkStartAt=now;
      var blinkOp=0;
      if(blinkStartAt){var ph=(now-blinkStartAt)/195;
        if(ph>=1){blinkStartAt=0;nextBlinkAt=now+2200+Math.random()*3200;}
        else blinkOp=Math.sin(ph*Math.PI);}
      ['imgBlink','pipBlink'].forEach(function(id){var el=porId(id);if(el&&el.style)el.style.opacity=blinkOp.toFixed(3);});
      var sway=Math.sin(t*TAU/(7.4-2.6*speakEnv)+speakEnv*Math.sin(t*TAU/2.9)*0.35);
      var hairA=0.9*(0.5+0.5*sway),hairB=0.9*(0.5-0.5*sway);
      var hairTr='rotate('+(sway*(1.1+1.6*speakEnv)).toFixed(3)+'deg) translateX('+(sway*(0.6+0.85*speakEnv)).toFixed(3)+'%)';
      [['imgHairA',hairA],['pipHairA',hairA],['imgHairB',hairB],['pipHairB',hairB]].forEach(function(p){
        var el=porId(p[0]);if(el&&el.style){el.style.opacity=p[1].toFixed(3);el.style.transform=hairTr;}});
      todos('.beard-layer').forEach(function(el){if(el.style)el.style.transform=
        'rotate('+((Math.sin(t*TAU/7.4-0.9)*0.9+speakEnv*Math.sin(t*TAU/1.7-0.6)*0.7)).toFixed(3)+'deg) '+
        'translate('+(sway*0.45).toFixed(3)+'%,'+((mouthLevel*0.55+speakEnv*0.1)).toFixed(3)+'%)';});
      todos('.body-layer').forEach(function(el){if(el.style)el.style.transform=
        'translateY('+(Math.sin(t*TAU/6.2)*0.4).toFixed(3)+'%) '+
        'rotate('+((Math.sin(t*TAU/9.3)*0.3+speakEnv*Math.sin(t*TAU/3.7)*0.55)).toFixed(3)+'deg)';});
      todos('.arm-layer').forEach(function(el){if(el.style)el.style.transform=
        'rotate('+((speakEnv*Math.sin(t*TAU/2.3)*3.0)).toFixed(3)+'deg) '+
        'translateY('+((speakEnv*Math.sin(t*TAU/2.3+0.7)*0.5)).toFixed(3)+'%)';});
      var bobY=Math.sin(t*TAU/5.6)*0.55+speakEnv*(Math.sin(t*TAU/1.7)*0.34+mouthLevel*0.38);
      var tilt=Math.sin(t*TAU/7.9)*0.6+speakEnv*Math.sin(t*TAU/3.1+1.2)*1.25;
      var tr='translateY('+bobY.toFixed(3)+'%) rotate('+tilt.toFixed(3)+'deg)';
      todos('.frames').concat(todos('.pip-img')).forEach(function(el){if(el.style)el.style.transform=tr;});
      return {estado:e,mouthLevel:mouthLevel,speakEnv:speakEnv};
    }
    if(typeof requestAnimationFrame==='function'){
      var loop=function(now){tick(now);requestAnimationFrame(loop);};
      requestAnimationFrame(loop);
    }else{setInterval(function(){tick();},50);tick();}
    window.__zeusFixAvatarEstado=estadoAtual;
    window.__zeusFixAvatarV61={tick:tick,mouthLevel:function(){return mouthLevel;}};
    window.__zeusFixAvatarV62=window.__zeusFixAvatarV61;
  });
  seguro('trade-real',function(){
    /* v28 nunca mostrar numero da previa: apaga ate o painel real chegar */
    seguro('trade-apagar-previa',function(){
      var card=document.querySelector('.trade'); if(!card)return;
      card.querySelectorAll('.trade-grid .v').forEach(function(v){v.textContent='--';});
      var live=card.querySelector('.live');
      if(live)live.innerHTML='<span class="dot-live"></span> atualizando painel real…';
      var posEl=card.querySelector('.pos b');
      if(posEl)posEl.textContent='conferindo posições reais…';
    });
    atualizarTrade();
    setInterval(function(){seguro('trade-30s',atualizarTrade);},30000);
  });
  /* v26 CONECTORES REAIS (Danilo 18:10: "conector esta tudo falso").
     A previa pintava status demo fixo e a folha dizia "Nesta previa /
     aqui nao abre login de verdade". Agora: status vem do servidor
     pareado GET /conectores (presenca de chave no env do bot, nunca
     valor). Conectado = ja funciona, sem logar de novo (Telegram e o
     bot @zeus_bunker_danilo_bot rodando com token no servidor).
     Nao conectado = verdade na tela + pagina oficial do servico,
     sem pedir senha/codigo no app. Servidor fora/sem parear =
     "sem conexao com o servidor do Zeus", nunca status falso.
     Nao remove elemento, sem MutationObserver, clique capturado na
     janela antes do handler demo da previa. */
  var CONN_MAP={
    'Spotify':['spotify'],'GitHub':['github'],'Slack':['slack'],
    'Busca na web':['tavily'],'Clima':['clima'],
    'Memória B2 / R2':['memoria_b2','r2'],'Telegram':['telegram'],
    'Binance':['binance_demo'],'Cloudflare':['r2'],
    'bot-hosting.net':['__servidor__'],'WhatsApp':['whatsapp'],
    'TikTok':['tiktok'],'LinkedIn':['linkedin'],'Zé Delivery':['ze_delivery'],
    'Gmail':['google'],'Google Agenda':['google'],'Google Drive':['google'],
    'Google Docs':['google'],'Planilhas Google':['google'],'Google Contatos':['google'],
    'Google Fotos':['google'],'YouTube':['google'],'Google Maps':['google'],'Google Voos':['google'],
    'Discord':['discord'],'Facebook':['facebook'],'Instagram':['facebook'],
    'Threads':['facebook'],'Messenger':['facebook'],'Notion':['notion'],
    'GitLab':['gitlab'],'Strava':['strava'],'X (Twitter)':['x'],
    'Mercado Livre':['mercado_livre']
  };
  /* v32 OAuth generico igual Muse p/ TODOS viaveis: nome -> provedor
     no servidor (/oauth/<id>/inicio). Sem OAuth publico (Ze, iFood,
     Nubank, bancos, streaming...) nao entra aqui: folha diz verdade. */
  var CONN_OAUTH={'Slack':'slack','GitHub':'github','Gmail':'google',
    'Google Agenda':'google','Google Drive':'google','Google Docs':'google',
    'Planilhas Google':'google','Google Contatos':'google','Google Fotos':'google',
    'YouTube':'google','Google Maps':'google','Google Voos':'google',
    'Discord':'discord','LinkedIn':'linkedin','TikTok':'tiktok',
    'Facebook':'facebook','Instagram':'facebook','Threads':'facebook',
    'Messenger':'facebook','Notion':'notion','GitLab':'gitlab',
    'Strava':'strava','X (Twitter)':'x','Mercado Livre':'mercado_livre'};
  var CONN_USO={
    'Spotify':'Comando sua conta de verdade: tocar CD/musica/curtidas, pausar, pular e volume na caixa aqui embaixo.',
    'GitHub':'Codigo do Zeus e da equipe: leio, proponho e publico pelo servidor.',
    'Slack':'Sala da equipe no canal #zeus, pelo servidor.',
    'Busca na web':'Pesquisa e noticias de verdade (Tavily) quando voce pergunta.',
    'Clima':'Tempo em Ipatinga e onde voce estiver, sem chave.',
    'Memória B2 / R2':'O que eu aprendo fica guardado ai e eu leio de volta.',
    'Telegram':'Sou eu mesmo: o bot @zeus_bunker_danilo_bot ja roda no servidor. Nao precisa logar nada aqui.',
    'Binance':'Conta demo do trade, pelo bot. Nunca dinheiro real.',
    'Cloudflare':'Memoria R2 do Zeus mora ai.',
    'bot-hosting.net':'Onde meu servidor roda 24h. Se voce esta lendo isto, ele respondeu.',
    'Relógio/data':'Hora e data de verdade, aqui dentro.',
    'Gemini':'Cerebro reserva: so entra se memoria e web nao resolverem.',
    'Groq':'Meu ouvido: transcreve sua voz no telefoninho.'
  };
  /* v29 destinos auditados: pagina de LOGIN/AUTORIZACAO oficial,
     nunca homepage nem docs (print Danilo: Slack caiu em docs).
     Slack e OAuth de verdade via servidor (inicio+callback). */
  var CONN_OFICIAL={
    'Telegram':'https://web.telegram.org/','WhatsApp':'https://web.whatsapp.com/',
    'Instagram':'https://www.instagram.com/accounts/login/',
    'TikTok':'https://www.tiktok.com/login',
    'Facebook':'https://www.facebook.com/login/',
    'Messenger':'https://www.messenger.com/login/',
    'Threads':'https://www.threads.net/login',
    'Discord':'https://discord.com/login','X (Twitter)':'https://x.com/i/flow/login',
    'LinkedIn':'https://www.linkedin.com/login',
    'YouTube':'https://accounts.google.com/ServiceLogin?service=youtube',
    'Gmail':'https://mail.google.com/','Google Agenda':'https://calendar.google.com/',
    'Google Drive':'https://drive.google.com/','Notion':'https://www.notion.so/login',
    'Netflix':'https://www.netflix.com/login','Binance':'https://www.binance.com/pt-BR/login',
    'Mercado Pago':'https://www.mercadopago.com.br/login',
    'PayPal':'https://www.paypal.com/signin','Nubank':'https://app.nubank.com.br/login',
    'Mercado Livre':'https://www.mercadolivre.com.br/login',
    'Amazon':'https://www.amazon.com.br/ap/signin','Shopee':'https://shopee.com.br/buyer/login',
    'iFood':'https://www.ifood.com.br/login','Zé Delivery':'https://www.ze.delivery/',
    'Uber':'https://auth.uber.com/login','Google Maps':'https://maps.google.com/',
    'Waze':'https://www.waze.com/','Booking.com':'https://account.booking.com/sign-in',
    'Airbnb':'https://www.airbnb.com.br/login','Tailscale':'https://login.tailscale.com/',
    'Alexa':'https://alexa.amazon.com.br/','Strava':'https://www.strava.com/login',
    'Trello':'https://trello.com/login','GitLab':'https://gitlab.com/users/sign_in',
    'Slack':'https://api.slack.com/apps?new_app=1&manifest_json=%7B%22display_information%22%3A%7B%22name%22%3A%22Zeus%22%2C%22description%22%3A%22Assistente%20pessoal%20Zeus%20conectado%20ao%20Slack%20de%20Danilo.%22%7D%2C%22features%22%3A%7B%22bot_user%22%3A%7B%22display_name%22%3A%22Zeus%22%2C%22always_online%22%3Atrue%7D%7D%2C%22oauth_config%22%3A%7B%22redirect_urls%22%3A%5B%22https%3A%2F%2F15mbxx2vv0.apps.bot-hosting.cloud%2Foauth%2Fslack%2Fcallback%22%5D%2C%22scopes%22%3A%7B%22bot%22%3A%5B%22chat%3Awrite%22%2C%22channels%3Aread%22%2C%22channels%3Ahistory%22%2C%22users%3Aread%22%5D%7D%7D%2C%22settings%22%3A%7B%22org_deploy_enabled%22%3Afalse%2C%22socket_mode_enabled%22%3Afalse%2C%22token_rotation_enabled%22%3Afalse%7D%7D','GitHub':'https://github.com/login',
    'Spotify':'https://accounts.spotify.com/login',
    'Outlook':'https://login.live.com/','OneDrive':'https://login.live.com/',
    'iCloud':'https://www.icloud.com/','Apple Music':'https://music.apple.com/login',
    'Prime Video':'https://www.primevideo.com/','Kindle':'https://www.amazon.com.br/ap/signin',
    'TradingView':'https://www.tradingview.com/accounts/signin/',
    'CoinGecko':'https://www.coingecko.com/account/sign_in',
    'Wise':'https://wise.com/login/','99':'https://99app.com/',
    'Google Home':'https://home.google.com/','Apple Saúde':'https://www.icloud.com/health/',
    'Streamlit Cloud':'https://share.streamlit.io/','Ulife (faculdade)':'https://ulife.com.br/',
    'MikroTik / roteador':'https://mikrotik.com/','Câmeras (CFTV)':'https://www.intelbras.com.br/'
  };
  /* Passo apos abrir, em pt-BR, na folha. Senha so na pagina oficial
     do servico, nunca dentro do Zeus. OAuth onde o servico permite
     com app registrado; sem app registrado, a folha diz o que falta. */
  var CONN_PASSO={
    'Slack':'Passo unico, em portugues: toca no botao grande Entrar no Slack, poe login e senha LA no Slack (nunca aqui), workspace novoworkspace-bpv3597. Depois volta aqui e toca Criar o app Zeus. Na tela em ingles: Sign into a different workspace = entrar em outra conta; Select a workspace = escolha novoworkspace-bpv3597; Next = continuar/criar. Sem fingir: so aparece Conectado depois da prova no servidor.',
    'GitHub':'Abre a pagina oficial do GitHub, loga LA (nunca aqui) e autoriza. Sem o app Zeus registrado no GitHub, logar sozinho nao me da acesso: falta registrar esse app uma vez pra autorizacao voltar automatica igual ao Slack.',
    'Spotify':'Ja funciona pelo servidor, Danilo, nao precisa logar de novo. A pagina oficial e so pra conferir sua conta.',
    'Telegram':'Sou eu mesmo rodando no servidor, nao precisa logar nada. A pagina oficial e so pra abrir o Telegram.',
    'WhatsApp':'Abre o WhatsApp Web oficial e pareia com o QR do seu celular, la na pagina deles. Senha/codigo nunca aqui dentro do Zeus.',
    'TikTok':'Se der o erro de conta nao autorizada, a sessao aqui dentro do Zeus esta logada em outra conta. Toca em Trocar conta abaixo: abre as configuracoes oficiais do TikTok, sai da conta errada, volta aqui e toca Conectar entrando como daniloemanuel1.',
    'LinkedIn':'Abre a pagina oficial, loga LA. Pra autorizacao voltar automatica pro Zeus falta registrar o app Zeus no LinkedIn uma vez; sem isso eu nao finjo conectado.',
    'Zé Delivery':'Abre a pagina oficial e loga LA. O Ze nao oferece autorizacao automatica pra app de terceiro, entao aqui eu nao finjo conectado.'
  };
  function passoGenerico(nome){
    if(CONN_OAUTH[nome])return 'Igual ao Muse, Danilo: toca em Abrir pagina oficial, o '+nome
      +' abre aqui dentro, voce poe seu login e senha LA na pagina deles (nunca aqui no Zeus), autoriza, '
      +'e a autorizacao volta sozinha pro meu servidor. Ai aparece Conectado aqui sem voce criar chave na mao. '
      +'Se ainda faltar registrar o app Zeus no '+nome+', eu te digo na hora o passo unico que falta, sem fingir.';
    return 'Abre a pagina oficial do '+nome+', poe seu login e senha LA na pagina deles (nunca aqui dentro do Zeus). '
      +'Verdade, Danilo: o '+nome+' nao oferece autorizacao automatica publica pra app de terceiro igual ao Slack/Google, '
      +'entao logar la nao me conecta aqui e eu nao marco conectado fingindo.';
  }
  /* v69 lista limpa (Danilo 20/12 12:03 + print 13:37): interno do
     Zeus (Gemini, Groq, B2/R2, busca, clima, relogio, Telegram,
     Binance demo, bot-hosting) funciona por dentro e SOME da tela.
     Visivel so plugin real dele; WhatsApp separado como pareamento.
     Sem X, sem Mercado Livre. */
  var CONN_VISIVEIS=['Spotify','Slack','GitHub','Google','Discord',
    'LinkedIn','TikTok','Facebook','Instagram','Notion','GitLab',
    'Strava','Shopee','WhatsApp'];
  CONN_MAP['Google']=['google']; CONN_MAP['Shopee']=['shopee'];
  CONN_OAUTH['Google']='google';
  CONN_USO['Google']='Seu e-mail e sua agenda, com autorizacao na pagina oficial do Google.';
  CONN_USO['Shopee']='Suas compras na Shopee, com autorizacao na pagina oficial.';
  CONN_USO['WhatsApp']='Pareamento separado, nao e plugin: pareia com seu celular, revogavel.';
  function limparListaConectores(){
    var visiveis=[];
    seguro('conectores-lista-limpa',function(){
      var extras=document.getElementById('zeusConnExtras');
      if(extras&&extras.remove)extras.remove();
      var linhas=document.querySelectorAll
        ?Array.prototype.slice.call(document.querySelectorAll('#viewConectores .menu-row')):[];
      linhas.forEach(function(linha){
        var btn=linha.querySelector?linha.querySelector('[data-conn]'):null;
        var nome=btn?(btn.getAttribute('data-conn')||''):'';
        if(nome==='Gmail'){ /* Google e um plugin so, nao sete linhas */
          nome='Google'; btn.setAttribute('data-conn','Google');
          var titulo=linha.querySelector?linha.querySelector('b'):null;
          if(titulo)titulo.textContent='Google';
        }
        if(CONN_VISIVEIS.indexOf(nome)>=0){visiveis.push(nome);return;}
        if(linha.remove)linha.remove();
        else if(linha.style)linha.style.display='none';
      });
      /* Spotify da lista e link, nao linha com botao */
      var spA=null;
      try{spA=document.querySelector?document.querySelector('#viewConectores a.conn-btn'):null;}catch(e){}
      if(spA&&visiveis.indexOf('Spotify')<0)visiveis.unshift('Spotify');
    });
    return visiveis;
  }
  var connEstado=null; /* null=sem conexao; {id:bool} real */
  var connOAuthUrl={}; /* v48 cartao 1 clique: URL oficial pre-buscada */
  var connPendente=null, connExtrasCriados=false;
  function connBotoes(){
    try{return document.querySelectorAll?Array.prototype.slice.call(
      document.querySelectorAll('button.conn-btn')):[];}catch(e){return [];}
  }
  function connConectado(nome){
    if(!connEstado)return null;
    var ids=CONN_MAP[nome]; if(!ids)return false;
    return ids.every(function(id){
      return id==='__servidor__'?true:!!connEstado[id];});
  }
  function pintarConectores(){
    seguro('conectores-pintar',function(){
      limparListaConectores(); /* v69 internos fora da tela, sempre */
      var btns=connBotoes().filter(function(b){
        return CONN_VISIVEIS.indexOf(b.getAttribute('data-conn')||'')>=0;});
      var ligados=0;
      btns.forEach(function(b){
        var nome=b.getAttribute('data-conn')||'';
        var on=connConectado(nome);
        if(on===null){b.textContent='Sem conexão';b.classList.remove('on');
          b.setAttribute('aria-pressed','false');return;}
        if(on)ligados++;
        b.textContent=on?'Conectado ✓':'Não conectado';
        b.classList.toggle('on',!!on);
        b.setAttribute('aria-pressed',on?'true':'false');
        b.setAttribute('data-locked','1'); /* v28 demo nunca destrava */
      });
      /* Spotify da lista e link "Abrir ↗" demo: vira status real */
      var spA=null;
      try{spA=document.querySelector?document.querySelector('#viewConectores a.conn-btn'):null;}catch(e){}
      if(spA){
        var spOn=connConectado('Spotify');
        spA.textContent=spOn===null?'Sem conexão':(spOn?'Conectado ✓':'Não conectado');
        spA.classList.toggle('on',!!spOn);
        spA.setAttribute('data-conn','Spotify');
        if(spOn)ligados++;
      }
      var total=btns.length+(spA?1:0);
      var txt=connEstado===null
        ?'Sem conexão com o servidor do Zeus — status real indisponível agora. Nada aqui é fingido: pareia no telefoninho ou tenta de novo.'
        :ligados+' conectados de verdade no servidor (de '+total+' da lista). O resto está não conectado, sem fingir.';
      var cc=document.getElementById('connCount'); if(cc)cc.textContent=txt+' ';
      var cm=document.getElementById('connMenuStatus');
      if(cm)cm.textContent=connEstado===null?'Sem conexão com o servidor'
        :ligados+' conectados de verdade · status real do servidor';
      var sub=null;
      try{sub=document.querySelector?document.querySelector('#viewConectores .sheet-sub'):null;}catch(e){}
      if(sub&&sub.childNodes&&sub.childNodes.length>1){
        /* troca o texto demo "na previa voce testa..." pela verdade */
        for(var i=0;i<sub.childNodes.length;i++){
          var no=sub.childNodes[i];
          if(no.nodeType===3&&/prévia|previa/i.test(no.textContent||''))
            no.textContent=' Status real, conferido no meu servidor: conectado já funciona sem logar de novo; não conectado eu te mostro a página oficial, sem pedir sua senha.';
        }
      }
      /* v69 sem extras internos: relogio/Gemini/Groq fora da tela */
    });
  }
  function atualizarConectores(){
    /* v45: status publico no servidor (sem segredo); navegador sem parear tambem ve a verdade e gera o link Autorizar. Pareamento segue valendo pras acoes. */
    var busca=fetch(url()+'/conectores',{headers:{'X-Zeus-Token':token()}})
      .then(function(r){return r.ok?r.json():null;}).catch(function(){return null;});
    var teto=new Promise(function(res){setTimeout(function(){res(null);},6000);});
    return Promise.race([busca,teto]).then(function(d){
      if(d&&Array.isArray(d.conectores)){
        connEstado={};
        d.conectores.forEach(function(c){connEstado[c.id]=!!c.conectado;});
      }else connEstado=null;
      pintarConectores();
      return connEstado;
    });
  }
  window.__zeusFixConectores={atualizar:atualizarConectores,pintar:pintarConectores,visiveis:CONN_VISIVEIS,limpar:limparListaConectores,
    estado:function(){return connEstado;},conectado:connConectado};

  /* v84 folha TikTok escura vazia (CEO 19:10): causa raiz no HTML da
     previa: viewLogin/viewWifi estao ANINHADAS dentro de
     viewConectores (divs conn-group sem fechar). viewConectores
     display:none escondia o filho mesmo com .on. Correcao no
     cliente servido: desaninhar pra filha direta do #sheet,
     forcar display, botao Fechar visivel, Escape/scrim/alca fecham. */
  function desaninharFolhaV84(){
    var folha=document.getElementById('sheet'); if(!folha||!folha.appendChild)return;
    ['viewLogin','viewWifi','viewConectores','viewMenu'].forEach(function(id){
      var v=document.getElementById(id);
      if(v&&v.parentNode!==folha)folha.appendChild(v);
    });
  }
  function fecharTudoFolhaV84(){
    seguro('folha-fechar-tudo',function(){
      ['viewMenu','viewConectores','viewWifi','viewLogin'].forEach(function(id){
        var v=document.getElementById(id);
        if(v){if(v.classList)v.classList.remove('on'); if(v.style)v.style.display='none';}
      });
      var folha=document.getElementById('sheet');
      if(folha&&folha.style)folha.style.display='none';
      var ph=document.getElementById('phone');
      if(ph&&ph.classList)ph.classList.remove('sheet-open');
    });
  }
  function garantirFecharFolhaV84(){
    desaninharFolhaV84();
    var vl=document.getElementById('viewLogin'); if(!vl)return null;
    var velho=document.getElementById('zeusFolhaFechar');
    if(velho)return velho;
    var b=document.createElement('button');
    b.id='zeusFolhaFechar'; b.textContent='Fechar ✕';
    b.setAttribute('style','display:block;width:100%;min-height:50px;font-size:16px;'
      +'margin:0 0 14px;background:#2c2c2f;color:#fff;border:1px solid #555;'
      +'border-radius:999px;font-weight:700;box-sizing:border-box;cursor:pointer');
    b.addEventListener('click',function(ev){if(ev&&ev.preventDefault)ev.preventDefault();fecharTudoFolhaV84();});
    if(vl.firstChild&&vl.insertBefore)vl.insertBefore(b,vl.firstChild);
    else if(vl.appendChild)vl.appendChild(b);
    return b;
  }
  window.__zeusFixFolhaV84={desaninhar:desaninharFolhaV84,fecharTudo:fecharTudoFolhaV84,garantirFechar:garantirFecharFolhaV84};
  seguro('folha-fechar-v84',function(){
    desaninharFolhaV84(); garantirFecharFolhaV84();
    document.addEventListener('keydown',function(ev){
      if(ev&&(ev.key==='Escape'||ev.keyCode===27))fecharTudoFolhaV84();
    });
    var scrim=document.getElementById('scrim');
    if(scrim&&scrim.addEventListener)scrim.addEventListener('click',fecharTudoFolhaV84);
    var folha=document.getElementById('sheet');
    if(folha&&folha.querySelector){
      var grab=folha.querySelector('.grab');
      if(grab&&grab.addEventListener){grab.style.cursor='pointer';
        grab.addEventListener('click',fecharTudoFolhaV84);}
    }
  });
  function abrirFolhaConector(nome){
    seguro('conector-folha',function(){
      var on=connConectado(nome);
      connPendente={nome:nome,on:on};
      var titulo=document.getElementById('loginTitle');
      var st=document.getElementById('loginStatus');
      var nota=document.getElementById('loginPreviewNote');
      var btn=document.getElementById('loginConfirmBtn');
      var icone=document.getElementById('loginIcon');
      if(icone)icone.textContent=(nome||'?').charAt(0);
      if(titulo)titulo.textContent=on===null?nome:(on?nome+' conectado ✓':nome+' não conectado');
      if(st)st.textContent=on===null
        ?'Sem conexão com o servidor do Zeus agora, então não vou fingir status. Pareia no telefoninho (código do Telegram) e abre aqui de novo.'
        :(on?(CONN_USO[nome]||'Já está ligado no meu servidor e funcionando. Não precisa logar de novo.')
            :'Ainda não está ligado no Zeus. Eu não peço sua senha nem código aqui dentro.');
      if(nota){
        var pai=nota.parentElement;
        var cab=pai&&pai.querySelector?pai.querySelector('b'):null;
        if(cab)cab.textContent='No Zeus de verdade';
        nota.textContent=on===null
          ?'Status real vem do meu servidor. Sem ele responder, eu mostro isso — nunca um conectado falso.'
          :(on?'Conectado de verdade, conferido no servidor agora. Toque em Usar agora que eu executo aqui dentro.'
              :(CONN_PASSO[nome]||passoGenerico(nome)));
      }
      if(btn)btn.textContent=on===null?'Entendido'
        :(on?'Usar agora':(CONN_OFICIAL[nome]?'Abrir página oficial':'Entendido'));
      /* v83 folha branca (teste CEO 18:01): abrirFolha nao resetava
         o scroll do #sheet (lista de conectores rolada) nem tirava
         'screen'/outras views — folha abria rolada alem do conteudo
         curto do login = branco travado sem Trocar conta visivel.
         Agora: so viewLogin on, sem screen, scroll zerado. */
      try{
        var todas=document.querySelectorAll?document.querySelectorAll('.sheet-view'):[];
        Array.prototype.forEach.call(todas,function(v){
          if(v&&v.classList)v.classList.toggle('on',v.id==='viewLogin');});
      }catch(e){}
      ['viewMenu','viewConectores','viewWifi','viewLogin'].forEach(function(id){
        var v=document.getElementById(id);
        if(v&&v.classList)v.classList.toggle('on',id==='viewLogin');
      });
      desaninharFolhaV84(); garantirFecharFolhaV84();
      var folha=document.getElementById('sheet');
      if(folha){if(folha.classList)folha.classList.remove('screen');
        if(folha.style){folha.style.display='block';folha.style.visibility='visible';folha.style.opacity='1';}
        folha.scrollTop=0;}
      ['viewMenu','viewConectores','viewWifi'].forEach(function(id){
        var v=document.getElementById(id); if(v&&v.style)v.style.display='none';});
      var vl=document.getElementById('viewLogin');
      if(vl){vl.scrollTop=0; if(vl.style){vl.style.display='block';
        vl.style.visibility='visible';vl.style.opacity='1';vl.style.color='#fff';}}
      garantirBotaoTrocarContaTikTok(nome);
      var ph=document.getElementById('phone');
      if(ph&&ph.classList)ph.classList.add('sheet-open');
    });
  }
  /* v78 TikTok non_sandbox_target (Danilo 20/12 16:07): sessao
     dentro do webview do Zeus e OUTRA conta. Botao Trocar conta
     abre a pagina oficial de configuracoes do TikTok (Sair fica
     la), depois voltar e Conectar logando daniloemanuel1. */
  var TIKTOK_TROCAR_CONTA_URL='https://www.tiktok.com/setting';
  function garantirBotaoTrocarContaTikTok(nome){
    var velho=document.getElementById('zeusTikTokTrocarConta');
    if(velho&&velho.parentNode)velho.parentNode.removeChild(velho);
    if(nome!=='TikTok')return null;
    var btn=document.getElementById('loginConfirmBtn');
    if(!btn||!btn.parentNode)return null;
    var a=document.createElement('a');
    a.id='zeusTikTokTrocarConta'; a.href=TIKTOK_TROCAR_CONTA_URL;
    a.textContent='Trocar conta do TikTok (sair da conta errada)';
    a.setAttribute('style','display:flex;align-items:center;justify-content:center;width:100%;min-height:50px;'
      +'font-size:15px;margin-top:10px;background:#2c2c2f;color:#fff;border:1px solid #555;border-radius:999px;font-weight:700;text-decoration:none;box-sizing:border-box');
    btn.parentNode.insertBefore(a,btn.nextSibling||null);
    a.addEventListener('click',function(){
      feedbackConector('TikTok','Abrindo o TikTok oficial: sai da conta errada em Configuracoes, volta aqui e toca Conectar como daniloemanuel1.');
    });
    return a;
  }
  window.__zeusFixTikTokTrocarConta={url:TIKTOK_TROCAR_CONTA_URL,garantir:garantirBotaoTrocarContaTikTok};
  function fecharFolhaConector(){
    seguro('conector-fechar',function(){
      desaninharFolhaV84();
      ['viewMenu','viewConectores','viewWifi','viewLogin'].forEach(function(id){
        var v=document.getElementById(id);
        if(v&&v.classList)v.classList.toggle('on',id==='viewConectores');
        if(v&&v.style)v.style.display=(id==='viewConectores'?'block':'none');
      });
      var folha=document.getElementById('sheet');
      if(folha&&folha.style)folha.style.display='block';
      atualizarConectores();
    });
  }
  function usarConector(nome){
    seguro('conector-usar',function(){
      if(nome==='Spotify'){mostrarCaixaSpotify('Spotify conectado ✓','Caixa ativa');
        bolha('zeus','Spotify conectado de verdade, Danilo. Caixa aqui embaixo: fala "toca o CD do Amado Batista" ou usa volume, pular e pausar.');return;}
      if(nome==='Relógio/data'){
        var agora=new Date();
        bolha('zeus','Agora são '+agora.toLocaleTimeString('pt-BR',{hour:'2-digit',minute:'2-digit'})
          +' de '+agora.toLocaleDateString('pt-BR')+', Danilo. Relógio de verdade, aqui dentro.');return;}
      if(nome==='Binance'){atualizarTrade();
        bolha('zeus','Binance demo conectada pelo bot, Danilo. O card do trade aqui embaixo é o painel real, atualizado sozinho.');return;}
      if(nome==='Telegram'){bolha('zeus','Telegram conectado de verdade: sou eu, @zeus_bunker_danilo_bot, rodando no servidor. Fala comigo lá ou aqui, é o mesmo Zeus.');return;}
      if(nome==='Busca na web'){bolha('zeus','Busca conectada de verdade. Pergunta qualquer coisa que eu pesquiso e te respondo na hora.');return;}
      if(nome==='Clima'){bolha('zeus','Clima conectado. Pergunta "como tá o tempo em Ipatinga" que eu te falo.');return;}
      bolha('zeus',nome+' conectado de verdade no meu servidor, Danilo. '+(CONN_USO[nome]||'Já está funcionando, sem logar de novo.'));
    });
  }
  /* v28 RAIZ do conector mentiroso (teste 18:44): o HTML da previa ja
     nasce com 6 botoes 'Conectado' hardcoded e o handler demo dela
     (openConnLogin + loginConfirmBtn) alterna conectado sem validar
     nada. Neutralizar na fonte: (1) pintar 'Verificando' e tirar o
     'on' ANTES de qualquer fetch; (2) data-locked em todos (demo so
     mostra toast); (3) clonar botoes/folha pra ARRANCAR os listeners
     demo, mantendo elemento/id/classe (openSheet nao quebra). Status
     so muda com prova do servidor em pintarConectores. */
  seguro('conectores-neutralizar-demo',function(){
    connBotoes().forEach(function(b){
      b.classList.remove('on'); b.textContent='Verificando…';
      b.setAttribute('data-locked','1'); b.setAttribute('aria-pressed','false');
    });
    var spA=null;
    try{spA=document.querySelector?document.querySelector('#viewConectores a.conn-btn'):null;}catch(e){}
    if(spA){spA.classList.remove('on');spA.textContent='Verificando…';
      spA.removeAttribute('href');spA.setAttribute('data-conn','Spotify');}
    function arrancar(el){
      if(el&&el.cloneNode&&el.parentNode&&el.parentNode.replaceChild){
        var novo=el.cloneNode(true); el.parentNode.replaceChild(novo,el); return novo;}
      return el;
    }
    connBotoes().forEach(arrancar);
    ['loginConfirmBtn','loginBackBtn','loginCancelBtn'].forEach(function(id){
      arrancar(document.getElementById(id));});
  });

  /* v34 PLUGIN VISIVEL (teste Danilo v33: nao funcionou): causas:
     (1) sem app registrado, OAuth caia em folha "Entendido" = beco;
     (2) clique esperava fetch /conectores ate 6s sem feedback;
     (3) location.href programatico pode ser cancelado pelo WKWebView.
     Agora: feedback NA HORA no botao + folha instantanea com ANCORA
     real pra pagina oficial (toque do Danilo navega), e OAuth sem
     registro mostra a verdade E o botao de abrir a pagina oficial. */
  function feedbackConector(nome,txt){
    seguro('conector-feedback',function(){
      var el=document.getElementById('zeusConnFeedback');
      if(!el){el=document.createElement('div');el.id='zeusConnFeedback';
        el.style.cssText='position:fixed;left:50%;transform:translateX(-50%);bottom:96px;z-index:99999;'
          +'background:#fff;color:#000;font:700 15px -apple-system,sans-serif;padding:12px 18px;'
          +'border-radius:999px;box-shadow:0 8px 28px rgba(0,0,0,.5);max-width:88vw;text-align:center';
        document.body.appendChild(el);}
      el.textContent=txt; el.style.display='block';
      clearTimeout(el._t); el._t=setTimeout(function(){el.style.display='none';},2600);
    });
  }
  window.__zeusFixFeedbackConector=feedbackConector;
  function folhaComLinkOficial(nome,notaExtra){
    abrirFolhaConector(nome);
    seguro('conector-link-oficial',function(){
      var btn=document.getElementById('loginConfirmBtn');
      var urlOficial=CONN_OFICIAL[nome];
      if(notaExtra){var nota=document.getElementById('loginPreviewNote');
        if(nota)nota.textContent=notaExtra;}
      if(btn&&urlOficial){
        var a=document.createElement('a');
        a.id='loginConfirmBtn';
        if(nome==='Slack'){ /* v44 universal: app registrado, clicar=autorizar oficial */
          a.href='#'; a.textContent='Preparando autorização no Slack…';
          var notaS=document.getElementById('loginPreviewNote');
          if(notaS){notaS.style.cssText='font-size:14px;line-height:1.45;font-weight:400;text-align:left';
            notaS.innerHTML='Toca em <b>Autorizar no Slack</b>: abre a página oficial, você loga <b>lá</b> (nunca aqui), autoriza e volta sozinho conectado. Sem criar app, sem chave na mão.';}
          var b2velho=document.getElementById('zeusSlackCriar');
          if(b2velho&&b2velho.parentNode)b2velho.parentNode.removeChild(b2velho);
        }else{ a.href=urlOficial; a.textContent='Abrir página oficial do '+nome+' ↗'; }
        a.setAttribute('style','display:flex;align-items:center;justify-content:center;width:100%;min-height:54px;'
          +'font-size:16px;margin-top:16px;background:#fff;color:#000;border-radius:999px;font-weight:700;text-decoration:none;box-sizing:border-box');
        btn.parentNode.replaceChild(a,btn);
        garantirBotaoTrocarContaTikTok(nome);
        a.addEventListener('click',function(){feedbackConector(nome,'Abrindo a página oficial do '+nome+'…');});
      }else if(btn){btn.textContent='Entendido';}
    });
  }
  window.__zeusFixFolhaLink=folhaComLinkOficial;
  function prebuscarOAuth(){
    /* v75: SEM pre-busca de OAuth. Buscar /inicio de todos os
       provedores ao abrir queimava o limite do servidor e o clique
       de verdade do Danilo caia em 'Muitas tentativas' (15:22).
       Clique busca fresco na hora e abre a pagina oficial. */
    return;
  }
  window.__zeusFixPrebuscarOAuth=prebuscarOAuth;
  function navegarConector(nome,confirmado){
    feedbackConector(nome,'Abrindo '+nome+'…');
    /* v82 Iris: TikTok nao conectado NUNCA navega direto pro
       authorize (conta errada na sessao = non_sandbox_target).
       Primeiro toque abre a folha: Trocar conta + Conectar como
       daniloemanuel1. Authorize so no toque confirmado. */
    if(nome==='TikTok'&&!confirmado&&connConectado(nome)!==true){
      abrirFolhaConector(nome);
      seguro('tiktok-folha-conta',function(){
        var notaT=document.getElementById('loginPreviewNote');
        if(notaT)notaT.textContent='Confere a conta antes, Danilo: o Zeus só conecta como daniloemanuel1. Se o TikTok aqui dentro estiver em outra conta, toca Trocar conta, sai dela, volta e aí toca Conectar.';
        var btnT=document.getElementById('loginConfirmBtn');
        if(btnT){btnT.removeAttribute('href');btnT.textContent='Conectar como daniloemanuel1';}
        garantirBotaoTrocarContaTikTok(nome);
      });
      return;
    }
    if(CONN_OAUTH[nome]){
      var prov=CONN_OAUTH[nome];
      var pronta=connOAuthUrl[prov];
      if(pronta&&Date.now()-pronta.ts<8*60*1000){location.href=pronta.url;return;} /* v48 1 clique direto pagina oficial login/senha la */
      /* folha JA, sem esperar rede: clique sempre age visivel.
         Iris e1208301 20/12: durante a conferencia NENHUM link de login solto
         (Danilo caiu no login do TikTok sem retorno + popup bloqueado).
         Botao travado ate o servidor dizer: autoriza ou folha verdade. */
      abrirFolhaConector(nome);
      seguro('conector-conferindo',function(){
        var notaC=document.getElementById('loginPreviewNote');
        if(notaC)notaC.textContent='Conferindo no meu servidor se a autorização automática do '+nome+' já está pronta…';
        var btnC=document.getElementById('loginConfirmBtn');
        if(btnC){btnC.removeAttribute('href');btnC.textContent='Conferindo…';}
      });
      fetch(url()+'/oauth/'+prov+'/inicio',{headers:{'X-Zeus-Token':token()}})
        .then(function(r){return r.json().catch(function(){return null;});}) /* v72 429 tambem tem verdade no corpo */
        .then(function(d){
          if(d&&d.ok&&d.url){
            /* v75 sem pre-busca: clique busca fresco e navega direto
               pra pagina oficial, sem folha nem segundo toque */
            connOAuthUrl[prov]={url:d.url,ts:Date.now()};
            location.href=d.url;
            return;
          }
          /* v72 folha falta-registrar SO se o servidor disser
             falta=registrar. TikTok/GitHub/Google/Slack ja
             cadastrados: limite/rede vira verdade propria, nunca
             falta registrar falso (print Danilo 14:27). */
          var faltaRegistrar=!!(d&&d.falta);
          registrarErro('autorizacao do conector',nome,(d&&d.passo)||'servidor nao entregou a autorizacao','mostrar a verdade na folha, sem mandar logar a toa',false);
          abrirFolhaConector(nome);var notaF=document.getElementById('loginPreviewNote');
          if(nome==='TikTok'&&d&&/non_sandbox_target/i.test(String(d.passo||d.erro||''))){
            if(notaF)notaF.textContent='A conta do TikTok logada aqui dentro do Zeus nao e a daniloemanuel1 autorizada, Danilo. Toca em Trocar conta abaixo, sai da conta errada nas configuracoes oficiais do TikTok, volta aqui e toca Conectar entrando como daniloemanuel1.';
          }else if(notaF)notaF.textContent=faltaRegistrar?d.passo:((d&&d.passo)||('Meu servidor não entregou a autorização do '+nome+' agora, Danilo. O cadastro já existe; espera um pouco e toca de novo que abre a página oficial.'));
          var btnF=document.getElementById('loginConfirmBtn');if(btnF){btnF.removeAttribute('href');btnF.textContent='Entendido';}
        }).catch(function(){
          /* Iris e1208301 20/12: sem servidor, verdade — nunca login solto sem retorno */
          registrarErro('autorizacao do conector',nome,'nao consegui falar com meu servidor','mostrar a verdade na folha, sem mandar logar a toa',false);
          abrirFolhaConector(nome);
          var notaE=document.getElementById('loginPreviewNote');
          if(notaE)notaE.textContent='Não consegui falar com meu servidor agora, Danilo. Não vou te mandar logar no '+nome+' à toa: sem a autorização voltar pro Zeus, logar lá não conecta nada. Tenta de novo daqui a pouco.';
          var btnE=document.getElementById('loginConfirmBtn');
          if(btnE){btnE.removeAttribute('href');btnE.textContent='Entendido';}
        });
      return;
    }
    if(CONN_OFICIAL[nome]){folhaComLinkOficial(nome);return;}
    abrirFolhaConector(nome);
  }
  window.__zeusFixNavegarConector=navegarConector;
  /* Iris e1208301 20/12: voltou da pagina oficial = status atualiza sozinho */
  seguro('conectores-volta',function(){
    window.addEventListener('focus',function(){atualizarConectores();});
    document.addEventListener('visibilitychange',function(){
      if(!document.hidden)atualizarConectores();});
  });
  seguro('conectores-cliques',function(){
    window.addEventListener('click',function(ev){
      seguro('conector-clique',function(){
        var alvo=ev.target; if(!alvo||!alvo.closest)return;
        if(alvo.closest('#connectorsBtn')){atualizarConectores().then(prebuscarOAuth);return;}
        var b=alvo.closest('button.conn-btn, a.conn-btn');
        if(!b){var linha=alvo.closest('#viewConectores .menu-row');
          if(linha&&linha.querySelector)b=linha.querySelector('button.conn-btn, a.conn-btn');}
        if(b){
          ev.preventDefault();ev.stopPropagation();ev.stopImmediatePropagation();
          var nome=b.getAttribute('data-conn')||'Spotify';
          /* v33 clique no botao AGE na hora (Danilo: botao nao
             funcionava = folha + bolha escondida atras dela).
             Nao conectado OAuth/oficial: navega direto location.href.
             Conectado/sem destino: folha. */
          /* v34 age NA HORA: nao espera /conectores (espera = "nao
             funciona"). Estado desconhecido: botao pintado manda. */
          feedbackConector(nome,'Abrindo '+nome+'…');
          var on=connConectado(nome);
          if(on===null)on=/conectado/i.test(b.textContent||'')&&!/não|nao/i.test(b.textContent||'');
          if(on===false&&(CONN_OAUTH[nome]||CONN_OFICIAL[nome]))navegarConector(nome);
          else abrirFolhaConector(nome);
          if(connEstado===null)atualizarConectores();
          return;
        }
        if(alvo.closest('#loginConfirmBtn')){
          var lc=alvo.closest('#loginConfirmBtn');
          if(lc.tagName==='A'&&lc.getAttribute('href'))return; /* v34 ancora oficial navega */
          ev.preventDefault();ev.stopPropagation();ev.stopImmediatePropagation();
          var p=connPendente||{nome:'',on:null};
          if(p.on===true){fecharFolhaConector();usarConector(p.nome);}
          else if(p.on===false&&(CONN_OAUTH[p.nome]||CONN_OFICIAL[p.nome]))navegarConector(p.nome,true);
          else fecharFolhaConector();
          return;
        }
        if(alvo.closest('#loginBackBtn,#loginCancelBtn')){
          ev.preventDefault();ev.stopPropagation();ev.stopImmediatePropagation();
          fecharFolhaConector();
        }
      });
    },true);
    atualizarConectores().then(prebuscarOAuth);
    setInterval(function(){seguro('conectores-60s',function(){atualizarConectores();});},60000); /* v72 sem pre-busca no relogio: so ao abrir a lista */
    /* v44: voltou da pagina oficial -> status conectado sozinho */
    if(document.addEventListener)document.addEventListener('visibilitychange',function(){if(!document.hidden)atualizarConectores();});
    window.addEventListener('pageshow',function(){atualizarConectores();});
  });

  window.__zeusFixEstado=function(){return {auto:auto,gravando:gravando,micMudo:micMudo,pareado:pareado()};};
})();

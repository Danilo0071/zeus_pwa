/* Zeus app fix v25 (remoto, sem IPA): correcao minima pos-copia literal.
   So tres coisas: avatar centralizado, telefoninho/microfone donos da
   escuta (grava -> /stt do servidor -> respondTo da previa) e UMA voz
   Jarvis (/tts do servidor; voz do aparelho nunca).
   Sem Spotify, sem remover elemento da previa, sem MutationObserver:
   a v5 removia #viewWifi/#wifiRow e o openSheet da previa quebrava em
   null.classList, matando os botoes de menu/folha. Aqui cada modulo
   roda isolado em try/catch: se um falhar, o resto da previa vive. */
(function(){
  'use strict';
  if(window.__zeusFixV25)return; window.__zeusFixV25=true;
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


  /* v16: abrir o Zeus nao pode pausar o Spotify. Nenhum mic, TTS,
     play() ou AudioContext da previa antes do toque no
     telefoninho/mic; a previa destravava audio em qualquer toque
     (primeVoice/spEnsureAudio) e mudava a sessao pra playback. */
  var audioLiberado=false;
  function liberarAudio(){audioLiberado=true;}
  window.__zeusFixAudioLiberado=function(){return audioLiberado;};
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
  function status(t){if(/ouvindo/i.test(String(t||'')))t='te esperando';seguro('status',function(){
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
      entrada.addEventListener('keydown',function(e){if(e.key==='Enter')tentar();});
    });
  }
  window.__zeusFixPedirPareamento=pedirPareamento;

  /* 2) Uma voz so: speechSynthesis da previa vira TTS Jarvis do
     servidor. Sem parear, silencio + texto na tela (nunca a voz
     feminina/desconhecida do aparelho). */
  var filaTts=[], tocandoTts=false, ultimoTts='', ultimoTtsTs=0, cacheTts={};
  function tocarTts(u){
    /* v12: mesma frase repetida (previa + falarJarvis) fala UMA vez */
    var agora=Date.now(), txt=String(u&&u.text||'').trim();
    if(txt&&txt===ultimoTts&&agora-ultimoTtsTs<10000){
      setTimeout(function(){try{if(u.onend)u.onend({});}catch(e){}},30); return;
    }
    ultimoTts=txt; ultimoTtsTs=agora;
    /* v24: fala por frases: primeira sai rapido, resto enfileira e
       le o texto TODO sem esperar gerar o audio inteiro. */
    var frases=txt.match(/[^.!?]+[.!?]+|[^.!?]+$/g)||[txt];
    var pedacos=[], atual='';
    frases.forEach(function(f){f=f.trim();if(!f)return;
      if(atual&&(atual+' '+f).length>(pedacos.length?170:90)){pedacos.push(atual);atual=f;}
      else atual=atual?atual+' '+f:f;});
    if(atual)pedacos.push(atual);
    if(pedacos.length>1){
      pedacos.forEach(function(ped,i){
        filaTts.push({text:ped,
          onstart:i===0?u.onstart:null,
          onend:i===pedacos.length-1?u.onend:null,
          onerror:i===pedacos.length-1?u.onerror:null});
      });
    }else filaTts.push(u); if(tocandoTts)return; tocandoTts=true;
    (function proximo(){
      var atual=filaTts.shift();
      if(!atual){tocandoTts=false;return;}
      var avancou=false;
      function avancar(){if(avancou)return;avancou=true;proximo();}
      var chaveCache=String(atual.text||'');
      (cacheTts[chaveCache]?Promise.resolve(cacheTts[chaveCache])
        :fetch(url()+'/tts',{method:'POST',
          headers:{'Content-Type':'application/json','X-Zeus-Token':token()},
          body:JSON.stringify({texto:atual.text})})
        .then(function(r){if(!r.ok)throw new Error(r.status);return r.blob();})
        .then(function(b){cacheTts[chaveCache]=b;return b;}))
      .then(function(b){
        var a=document.getElementById('vozPlayer')||new Audio();
        a.src=URL.createObjectURL(b); a.volume=1; a.muted=false; a.playbackRate=1.0;
        a.onplaying=function(){if(atual.onstart)atual.onstart({});};
        a.onended=function(){if(atual.onend)atual.onend({});avancar();};
        setTimeout(avancar,4000+String(atual.text||'').length*110); /* v23 fila nunca trava */
        a.onerror=function(){if(atual.onerror)atual.onerror({error:'tts'});avancar();};
        var p=a.play(); if(p&&p.catch)p.catch(function(){if(atual.onerror)atual.onerror({error:'play'});avancar();});
      })
      .catch(function(){if(atual.onerror)atual.onerror({error:'tts'});avancar();});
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
      if(!audioLiberado){setTimeout(function(){try{if(u.onerror)u.onerror({error:'audio-barrado-ate-telefoninho'});}catch(e){}},30);return;}
      if(Date.now()<(window.__zeusSpotifySilencioAte||0)){setTimeout(function(){try{if(u.onend)u.onend({});}catch(e){}},30);return;}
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

  /* Spotify real via servidor pareado + calculadora cientifica.
     Roteia ANTES da previa (que tocava demo iTunes): artista/CD,
     musica, curtidas, playlist, pausar/pular/voltar e volume da
     conta/Alexa. Volume sem dizer "sua voz" e do Spotify. */
  function semAcento(t){return String(t||'').toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g,'');}
  function ehSpotify(t){
    var n=semAcento(t);
    if(/sua voz|volume da (sua )?voz/.test(n))return false;
    return /spotify|curtida|playlist|pasta de musica|toca\s|pausa|continua a musica|pula|proxima musica|troca a musica|musica anterior|volta a musica|volume/.test(n);
  }
  window.__zeusFixEhSpotify=ehSpotify;
  var spotifySilencioAte=0;
  function falarJarvis(texto){
    if(Date.now()<spotifySilencioAte)return; /* v14: Spotify sem fala, nao pausa */
    seguro('falar-jarvis',function(){
      if(texto&&'speechSynthesis' in window&&window.SpeechSynthesisUtterance)
        window.speechSynthesis.speak(new SpeechSynthesisUtterance(texto));
    });
  }
  function comandoSpotify(texto){
    var t=String(texto||'').trim(), n=semAcento(t);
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
      bolha('zeus',resp); status('te esperando'); /* v14 nunca TTS em Spotify */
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
  function calcular(raw){
    var t=' '+semAcento(raw)+' ';
    if(!/calcul|conta|quanto (e|da|fica)|raiz|elevado|potencia|fatorial|seno|cosseno|tangente|logaritmo|\blog\b|\bln\b|por ?cento|%|\d\s*(dividido por|vezes|mais|menos)\s*\d|[\d)]\s*[-+*/x^÷]\s*[(]?\s*\d/.test(t)
       &&!/^(um|dois|tres|quatro|cinco|seis|sete|oito|nove|dez|vinte|trinta|quarenta|cinquenta|sessenta|setenta|oitenta|noventa|cem|cento|duzentos|trezentos|quatrocentos|quinhentos|seiscentos|setecentos|oitocentos|novecentos|mil)\b.*\b(mais|menos|vezes|dividido)\b/.test(t.trim()))
      return null;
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
    return /que horas|horas sao|que dia|data de hoje|chaveiro|guincho|joalheria|alianca|ouro|trade|saldo|posicao|meta do dia/.test(n);
  }
  function conversaServidor(texto){
    return fetch(url()+'/conversa',{method:'POST',
      headers:{'Content-Type':'application/json','X-Zeus-Token':token()},
      body:JSON.stringify({texto:texto})})
      .then(function(r){return r.ok?r.json():null;})
      .catch(function(){return null;});
  }
  window.__zeusFixConversa=conversaServidor;
  var ultimoMe='', ultimoMeTs=0;
  function rotear(texto){
    bolha('me',texto);
    var calc=null;
    seguro('calc',function(){calc=calcular(texto);});
    if(calc!==null){
      var resp='Isso ai da '+fmtCalc(calc)+', Danilo. Conta feita aqui dentro, na minha calculadora cientifica.';
      bolha('zeus',resp); falarJarvis(resp); status('te esperando'); return;
    }
    if(ehSpotify(texto)){comandoSpotify(texto);return;} spotifySilencioAte=0;window.__zeusSpotifySilencioAte=0;
    /* v23: resposta em texto SEM fala (pickVoice nulo -> clipe 404 ->
       silencio). Vigia a bolha nova do Zeus e fala via Jarvis se a
       previa nao falar; dedupe do tocarTts evita voz dobrada. */
    seguro('vigia-resposta',function(){
      var chat=document.getElementById('chat'); if(!chat)return;
      var antes=chat.querySelectorAll?chat.querySelectorAll('.msg.zeus').length:0;
      var tentativas=0;
      var iv=setInterval(function(){
        tentativas++;
        var msgs=chat.querySelectorAll?chat.querySelectorAll('.msg.zeus'):[];
        if(msgs.length>antes){
          var txt=String(msgs[msgs.length-1].textContent||'').trim();
          clearInterval(iv);
          setTimeout(function(){
            var a=document.getElementById('vozPlayer');
            var tocando=a&&!a.paused&&!a.ended&&a.currentTime>0;
            if(txt&&!tocando&&Date.now()>spotifySilencioAte)falarJarvis(txt);
          },250);
        }else if(tentativas>120)clearInterval(iv);
      },100);
    });
    var viaPrevia=function(){
      seguro('respondTo',function(){
        if(window.__zeusTest&&window.__zeusTest.respondTo)
          window.__zeusTest.respondTo(texto);
      });
    };
    if(pareado()&&!intentLocal(texto)){
      conversaServidor(texto).then(function(r){
        if(r&&r.resposta){
          bolha('zeus',r.resposta); falarJarvis(r.resposta); status('te esperando');
        }else viaPrevia();
      });
    }else viaPrevia();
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
  var interimEl=null, parcial='', utteranceAtiva=false;
  function mostrarInterim(txt){
    txt=String(txt||'').trim();
    if(!txt||/ouvindo/i.test(txt))return; /* v14 so palavras transcritas */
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
             ph.classList.toggle('listening',gravando);}
    });
  }
  var repareoTentado=false;
  function reparearUmaVez(){
    if(repareoTentado)return; repareoTentado=true;
    try{localStorage.removeItem('zeusAppToken');}catch(e){}
    var eraAuto=auto; pararEscuta();
    bolha('zeus','Danilo, minha ligacao com o servidor caiu no restart do bot. Cola o codigo novo que eu te mandei no Telegram (parear app) que eu volto a te ouvir.');
    pedirPareamento().then(function(ok){
      repareoTentado=false;
      if(ok){auto=eraAuto;marcarBotoes();sessaoEscuta();}
    });
  }
  window.__zeusFixReparear=reparearUmaVez;
  function transcrever(blob){
    return fetch(url()+'/stt',{method:'POST',
      headers:{'Content-Type':blob.type||'audio/mp4','X-Zeus-Token':token()},
      body:blob})
      .then(function(r){
        if(r.status===403){window.__zeusFixSttErro='403 token invalido';reparearUmaVez();return null;}
        if(!r.ok)return r.json().catch(function(){return null;}).then(function(d){
          window.__zeusFixSttErro='stt '+r.status+' '+String((d&&d.detalhe)||'').slice(0,90);
          return null;});
        return r.json();
      })
      .then(function(d){if(d&&d.texto!==undefined)window.__zeusFixSttErro='';
        return (d&&d.texto||'').trim();})
      .catch(function(e){window.__zeusFixSttErro='rede '+(e&&e.message||e);return '';});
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
    var pico=0; for(var k=0;k<amostras.length;k++){var a=Math.abs(amostras[k]);if(a>pico)pico=a;}
    var ganho=(pico>0.02&&pico<0.85)?Math.min(6,0.85/pico):1; /* v23 normaliza voz baixa */
    for(var i=0;i<n;i++){
      var ini=Math.floor(i*razao), fim=Math.max(ini+1,Math.floor((i+1)*razao));
      var soma=0,c=0;for(var j=ini;j<fim&&j<amostras.length;j++){soma+=amostras[j];c++;}
      var x=(c?soma/c:0)*ganho; x=Math.max(-1,Math.min(1,x));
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
  function sessaoEscuta(){
    if(gravando)return;
    if(!(navigator.mediaDevices&&navigator.mediaDevices.getUserMedia)){
      emergenciaNativa(); return;
    }
    gravando=true; marcarBotoes(); status('ouvindo você… pode falar');
    mostrarInterim('…');
    navigator.mediaDevices.getUserMedia({audio:{echoCancellation:true,noiseSuppression:true,autoGainControl:true}})
    .then(function(stream){
      streamAtual=stream;
      var ctx=null;
      try{ctx=new (window.AudioContext||window.webkitAudioContext)();}catch(e){}
      if(!ctx||!ctx.createMediaStreamSource||!ctx.createScriptProcessor){
        seguro('pcm-sem-ctx',function(){stream.getTracks().forEach(function(t){t.stop();});});
        gravando=false; streamAtual=null; marcarBotoes(); emergenciaNativa(); return;
      }
      if(ctx.resume)ctx.resume();
      var taxa=ctx.sampleRate||48000;
      /* v23: transcreve a FALA INTEIRA acumulada (nao pedacos de 1,4s
         cortados no meio da palavra, que voltavam tortos/islandeses),
         substituindo o interim; fechamento por silencio adaptativo
         ao ruido do ambiente + transcricao estavel. */
      var nivel=0, piso=0.004, falandoAgora=false, ultimoSom=0, inicioFala=0;
      var altoDesde=0, fila=Promise.resolve(), fechando=false, timer=null, seqStt=0, parcialTs=0;
      var buffer=[], bufferAmostras=0, preRoll=[], ultimoEnvio=0, amostrasEnviadas=0;
      var ultimaMudancaTexto=0;
      var src=ctx.createMediaStreamSource(stream);
      var proc=ctx.createScriptProcessor(4096,1,1);
      var mudo=ctx.createGain(); mudo.gain.value=0;
      proc.onaudioprocess=function(ev){
        if(!gravando)return;
        var d=ev.inputBuffer.getChannelData(0);
        var soma=0; for(var i=0;i<d.length;i++)soma+=d[i]*d[i];
        nivel=Math.sqrt(soma/d.length);
        if(falando())return; /* eco da voz dele nao entra na fala */
        if(falandoAgora){buffer.push(new Float32Array(d));bufferAmostras+=d.length;}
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
        if(texto){status('entendendo…');rotear(texto);}
        else if(!auto)bolha('zeus','Nao consegui transcrever agora, Danilo. Fala de novo ou escreve aqui embaixo.');
        if(auto){status('ouvindo você… pode falar');mostrarInterim('…');}
        else{encerrarSessao();status('te esperando');}
      }
      function transcreverBuffer(final){
        if(!bufferAmostras||bufferAmostras===amostrasEnviadas)return fila;
        var total=bufferAmostras, amostras=new Float32Array(total), off=0;
        buffer.forEach(function(p){amostras.set(p,off);off+=p.length;});
        amostrasEnviadas=total; ultimoEnvio=Date.now();
        var blob=codificarWav(amostras,taxa);
        var minhaSeq=++seqStt;
        fila=transcrever(blob).then(function(txt){
            if(minhaSeq<seqStt)return; /* v24: so a transcricao mais nova vale */
            txt=(txt||'').trim();
            var norm=semAcento(txt).replace(/[^a-z ]/g,'').trim();
            if(norm==='zeus danilo spotify amado batista ipatinga'
               ||norm.indexOf('transcreva em portugues')===0)txt='';
            if(txt&&txt!==parcial){
              parcial=txt; ultimaMudancaTexto=Date.now();
              mostrarInterim(parcial+' …');
            }else if(!txt&&!parcial&&window.__zeusFixSttErro){
              mostrarInterim('⚠ '+window.__zeusFixSttErro);
            }
            if(txt)parcialTs=Date.now();
        });
        return fila;
      }
      timer=setInterval(function(){
        if(!gravando){clearInterval(timer);timer=null;return;}
        var agora=Date.now();
        if(falando()&&auto){
          if(nivel>0.055){if(!altoDesde)altoDesde=agora;
            if(agora-altoDesde>220){calarTudo();altoDesde=0;falandoAgora=true;utteranceAtiva=true;inicioFala=agora;ultimoSom=agora;buffer=preRoll.slice();bufferAmostras=0;buffer.forEach(function(p){bufferAmostras+=p.length;});preRoll=[];
              status('ouvindo você… pode falar');}}
          else altoDesde=0;
          return;
        }
        var limiarFala=Math.max(0.016,piso*3.2);
        var limiarSilencio=Math.max(0.010,piso*2.0);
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
        if(agora-ultimoEnvio>(amostrasEnviadas?700:450)&&bufferAmostras>taxa*0.45)transcreverBuffer(false);
        var silencio=ultimoSom&&agora-ultimoSom>650;
        var estavel=parcial&&ultimaMudancaTexto&&agora-ultimaMudancaTexto>1600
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
      },80);
    })
    .catch(function(e){
      gravando=false; marcarBotoes();
      mostrarInterim('⚠ microfone: '+String((e&&e.name)||(e&&e.message)||e));
      emergenciaNativa();
    });
  }
  function pararEscuta(){
    auto=false; utteranceAtiva=false; parcial='';
    pararNativo();
    if(pararSessaoAtual)pararSessaoAtual();
    if(rec&&rec.state!=='inactive')try{rec.stop();}catch(e){}
    gravando=false; limparInterim(); marcarBotoes(); status('te esperando');
  }
  /* Token velho no aparelho nao pode pular a caixinha: valida no
     servidor antes de escutar; invalido limpa e pede codigo novo. */
  function validarToken(){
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
  function temPonteNativa(){
    try{return !!(window.webkit&&window.webkit.messageHandlers&&window.webkit.messageHandlers.zeus);}catch(e){return false;}
  }
  window.__zeusFixTemPonteNativa=temPonteNativa;
  function tocarTelefone(){liberarAudio();
    if(auto&&falando()){calarTudo();status('ouvindo você… pode falar');
      if(!gravando)sessaoEscuta();return;} /* barge-in pelo toque */
    calarTudo();
    if(auto){pararEscuta();return;}
    if(!pareado()){pedirPareamento().then(function(ok){
      if(ok){auto=true;marcarBotoes();sessaoEscuta();}});return;}
    auto=true; marcarBotoes(); sessaoEscuta(); validarToken();
  }
  function tocarMic(){liberarAudio();
    calarTudo(); /* barge-in: cala e escuta */
    if(gravando&&!auto){pararEscuta();return;}
    if(!pareado()){pedirPareamento().then(function(ok){if(ok)sessaoEscuta();});return;}
    auto=false; sessaoEscuta(); validarToken();
  }
  seguro('toques',function(){
    var ultimoToque=0;
    function dono(ev){
      var agora=Date.now();
      if(agora-ultimoToque<700)return true; /* click+touchend = um toque */
      ultimoToque=agora; return false;
    }
    [['phoneBtn',tocarTelefone],['pipPhoneBtn',tocarTelefone],['micBtn',tocarMic]]
    .forEach(function(par){
      var b=document.getElementById(par[0]); if(!b)return;
      ['click','touchend'].forEach(function(tipo){
        b.addEventListener(tipo,function(ev){
          ev.preventDefault();ev.stopPropagation();ev.stopImmediatePropagation();
          if(!dono(ev))par[1]();
        },true);
      });
    });
    window.addEventListener('click',function(ev){
      seguro('clique',function(){
        var alvo=ev.target;
        if(!alvo||!alvo.closest)return;
        if(alvo.closest('#phoneBtn,#pipPhoneBtn')){
          ev.preventDefault();ev.stopPropagation();ev.stopImmediatePropagation();
          if(!dono(ev))tocarTelefone();
        }else if(alvo.closest('#micBtn')){
          ev.preventDefault();ev.stopPropagation();ev.stopImmediatePropagation();
          if(!dono(ev))tocarMic();
        }
        else if(alvo.closest('#spBtn,#spConnPlay,[data-spotify-play]')){
          ev.preventDefault();ev.stopPropagation();ev.stopImmediatePropagation();
          comandoSpotify('toca minhas curtidas no Spotify');
        }
        /* qualquer outro botao: nao toca, e da previa */
      });
    },true);
  });
  seguro('composer-calc-spotify',function(){
    window.addEventListener('submit',function(ev){
      seguro('submit',function(){
        if(!ev.target||ev.target.id!=='composer')return;
        var input=document.getElementById('input');
        var v=input?input.value.trim():'';
        if(!v)return;
        var calc=null; seguro('calc-typed',function(){calc=calcular(v);});
        if(calc===null&&!ehSpotify(v))return; /* resto e da previa */
        ev.preventDefault();ev.stopPropagation();ev.stopImmediatePropagation();
        input.value='';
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
      }).join(' + ')+' · '+pos.length+' de 2 posições':'sem posição · 0 de 2 posições';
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
  seguro('trade-real',function(){
    atualizarTrade();
    setInterval(function(){seguro('trade-30s',atualizarTrade);},30000);
  });
  window.__zeusFixEstado=function(){return {auto:auto,gravando:gravando,pareado:pareado()};};
})();

/* Pareamento seguro do app Zeus v3 (sem novo IPA, sem token na pagina).
   v3: caixinha propria na pagina em vez de window.prompt — no WKWebView
   do iPhone o prompt nativo e ignorado em silencio, entao o codigo
   nunca aparecia. Endereco publico pre-preenchido (nao e segredo):
   Danilo so digita o codigo de 6 digitos que pede com "parear app"
   no Telegram autorizado. O servidor troca por token proprio,
   guardado so neste aparelho (localStorage zeusAppUrl/zeusAppToken). */
(function(){
  if(window.__zeusPareamentoV3)return; window.__zeusPareamentoV3=true;
  window.__zeusPareamento=true;
  var URL_PADRAO='https://15mbxx2vv0.apps.bot-hosting.cloud';
  window.__zeusAppUrlPadrao=URL_PADRAO;
  function pareado(){
    return !!(localStorage.getItem('zeusAppUrl')&&localStorage.getItem('zeusAppToken'));
  }
  window.__zeusPareado=pareado;
  window.__zeusParearCodigo=function(url,codigo){
    url=(url||URL_PADRAO).trim().replace(/\/$/,'');
    return fetch(url+'/parear',{method:'POST',
      headers:{'Content-Type':'application/json'},
      body:JSON.stringify({codigo:(codigo||'').trim()})})
      .then(function(r){return r.ok?r.json():null;})
      .then(function(d){
        if(!d||!d.token)return false;
        localStorage.setItem('zeusAppUrl',url);
        localStorage.setItem('zeusAppToken',d.token);
        return true;
      }).catch(function(){return false;});
  };
  function avisar(ok){
    if(window.__zeusTest&&window.__zeusTest.respondTo)
      window.__zeusTest.respondTo(ok
        ? 'Pareado, Danilo. Spotify e voz agora comandam de verdade aqui dentro.'
        : 'Codigo invalido ou vencido. Pede outro no Telegram: parear app.');
  }
  function pedirPareamento(){
    if(document.getElementById('zeusParearCaixa'))return Promise.resolve(false);
    return new Promise(function(resolve){
      var fundo=document.createElement('div');
      fundo.id='zeusParearCaixa';
      fundo.style.cssText='position:fixed;inset:0;z-index:99999;background:rgba(0,0,0,.72);display:flex;align-items:center;justify-content:center;padding:24px;box-sizing:border-box';
      fundo.innerHTML='<div style="background:#1c1c1e;color:#fff;border-radius:20px;padding:22px;width:100%;max-width:340px;box-sizing:border-box;font-family:-apple-system,sans-serif">'
        +'<div style="font-size:19px;font-weight:700;margin-bottom:8px">Parear o Zeus</div>'
        +'<div style="font-size:15px;opacity:.85;margin-bottom:16px">Digita o codigo de 6 digitos que o Zeus te mandou no Telegram.</div>'
        +'<input id="zeusParearCodigo" inputmode="numeric" autocomplete="one-time-code" maxlength="6" placeholder="000000" '
        +'style="width:100%;box-sizing:border-box;font-size:28px;letter-spacing:6px;text-align:center;padding:12px;border-radius:12px;border:1px solid #444;background:#000;color:#fff;margin-bottom:16px">'
        +'<button id="zeusParearOk" style="width:100%;padding:14px;border:0;border-radius:999px;background:#fff;color:#000;font-size:17px;font-weight:700;margin-bottom:10px">Parear</button>'
        +'<button id="zeusParearCancelar" style="width:100%;padding:12px;border:0;border-radius:999px;background:transparent;color:#fff;font-size:16px">Cancelar</button>'
        +'</div>';
      document.body.appendChild(fundo);
      var entrada=fundo.querySelector('#zeusParearCodigo');
      setTimeout(function(){try{entrada.focus();}catch(e){}},50);
      function fechar(valor){fundo.remove();resolve(valor);}
      fundo.querySelector('#zeusParearCancelar').addEventListener('click',function(){fechar(false);});
      fundo.querySelector('#zeusParearOk').addEventListener('click',function(){
        var codigo=(entrada.value||'').trim();
        if(!codigo){entrada.focus();return;}
        var url=localStorage.getItem('zeusAppUrl')||URL_PADRAO;
        window.__zeusParearCodigo(url,codigo).then(function(ok){avisar(ok);fechar(ok);});
      });
    });
  }
  window.__zeusPedirPareamento=pedirPareamento;
  function ehBotaoTocarSpotify(alvo){
    if(!alvo||!alvo.closest)return false;
    if(alvo.closest('#spConnPlay,[data-spotify-play]'))return true;
    var botao=alvo.closest('button,[role="button"]');
    if(!botao)return false;
    var texto=(botao.textContent||'').trim().toLowerCase();
    if(texto!=='tocar')return false;
    var linha=botao.closest('li,section,article,div');
    for(var i=0;linha&&i<5;i++){
      if(/spotify/i.test(linha.textContent||''))return true;
      linha=linha.parentElement;
    }
    return false;
  }
  /* Delegacao em captura no document: pega o botao mesmo se o menu
     for criado depois, e barra o handler demo ("pausado faixa 1")
     antes dele rodar enquanto nao houver pareamento. */
  document.addEventListener('click',function(ev){
    if(pareado())return;
    if(!ehBotaoTocarSpotify(ev.target))return;
    ev.preventDefault();
    ev.stopPropagation();
    if(ev.stopImmediatePropagation)ev.stopImmediatePropagation();
    pedirPareamento();
  },true);
})();

/* v4 anti-foto (18/12): app parecia foto, botoes mortos no iPhone.
   Sem erro de load no Chromium; no WKWebView o avatarTick a 60fps
   (mask/filter em ~20 camadas) satura CPU/GPU e qualquer overlay
   preso tampa os toques. Correcao remota, sem IPA:
   1) animacao limitada a ~30fps (boca/cabelo continuam fluidos);
   2) overlays nunca tampam toque fora do estado deles;
   3) erro JS vira aviso visivel, nunca foto muda;
   4) respondTo garantido mesmo se o init principal falhar. */
(function(){
  if(window.__zeusAntiFoto)return; window.__zeusAntiFoto=true;
  try{
    var rafOriginal=window.requestAnimationFrame.bind(window);
    var ultimo=0;
    window.requestAnimationFrame=function(cb){
      return rafOriginal(function(t){
        if(t-ultimo<33){ window.requestAnimationFrame(cb); return; }
        ultimo=t; cb(t);
      });
    };
  }catch(e){}
  try{
    var st=document.createElement('style');
    st.id='zeus-anti-foto';
    st.textContent='.pip{pointer-events:none !important}'
      +'.pip-card,.pip-phone{pointer-events:auto !important}'
      +'.phone:not(.sheet-open) .scrim{pointer-events:none !important;opacity:0 !important}'
      +'.phone:not(.sheet-open) .sheet{display:none !important}'
      +'.toast{pointer-events:none !important}'
      +'.avatar img,.pip-img img{pointer-events:none !important}'
      +'.capsule,.burger,.tabbar,.composer{z-index:30 !important}';
    document.head.appendChild(st);
    var preso=document.getElementById('zeusParearCaixa');
    if(preso)preso.remove();
  }catch(e){}
  function avisarErro(msg){
    try{
      var t=document.querySelector('.toast');
      if(t){t.textContent='⚠️ '+msg;t.classList.add('show');
        setTimeout(function(){t.classList.remove('show');},4000);}
    }catch(e){}
  }
  window.addEventListener('error',function(ev){
    avisarErro('Erro no app: '+((ev&&ev.message)||'desconhecido'));
  });
  window.addEventListener('unhandledrejection',function(){
    avisarErro('Algo falhou aqui dentro. Tenta de novo.');
  });
  /* respondTo de reserva: se o script principal nao registrou,
     a conversa ainda responde em vez de virar foto. */
  setTimeout(function(){
    if(window.__zeusTest&&window.__zeusTest.respondTo)return;
    window.__zeusTest=window.__zeusTest||{};
    window.__zeusTest.respondTo=function(texto){
      var chat=document.getElementById('chat'); if(!chat)return;
      var d=document.createElement('div'); d.className='msg zeus';
      d.textContent='Fala, Danilo. Recebi: "'+texto+'". Tô me recuperando aqui dentro, manda de novo.';
      chat.appendChild(d); chat.scrollTop=chat.scrollHeight;
    };
    avisarErro('Recuperei a conversa. Pode falar.');
  },1500);
})();

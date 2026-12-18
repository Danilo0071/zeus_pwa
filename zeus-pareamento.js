/* Pareamento seguro do app Zeus (sem novo IPA, sem token na pagina).
   Endereco publico pre-preenchido (nao e segredo): Danilo so digita o
   codigo de 6 digitos que pede com "parear app" no Telegram autorizado.
   O servidor troca por token proprio, guardado so neste aparelho
   (localStorage zeusAppUrl/zeusAppToken). */
(function(){
  if(window.__zeusPareamento)return; window.__zeusPareamento=true;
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
  function pedirPareamento(){
    var url=localStorage.getItem('zeusAppUrl')||URL_PADRAO;
    var codigo=window.prompt('Codigo de pareamento de 6 digitos (pede "parear app" no Telegram do Zeus):','')||'';
    if(!codigo.trim())return Promise.resolve(false);
    return window.__zeusParearCodigo(url,codigo).then(function(ok){
      if(window.__zeusTest&&window.__zeusTest.respondTo)
        window.__zeusTest.respondTo(ok
          ? 'Pareado, Danilo. Spotify e voz agora comandam de verdade aqui dentro.'
          : 'Codigo invalido ou vencido. Pede outro no Telegram: parear app.');
      return ok;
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

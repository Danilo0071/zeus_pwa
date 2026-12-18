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
  document.addEventListener('DOMContentLoaded',function(){
    var play=document.getElementById('spConnPlay');
    if(play)play.addEventListener('click',function(){
      if(!pareado())pedirPareamento();
    },true);
  });
})();

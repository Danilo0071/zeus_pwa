import WebKit

// Voz nativa em streaming: cada frase completa que aparece no chat
// vai na hora para a voz nativa do iPhone, sem esperar a resposta
// inteira e sem duplicar a voz da previa. Barge-in pelo microfone.
enum StreamingVoz {
    static let script = """
    (function(){
      if (window.__zStream) return; window.__zStream = 1;
      var faladas = {};
      function enviar(f) {
        f = String(f || '').trim();
        if (f.length < 2 || faladas[f]) return;
        faladas[f] = 1;
        if (!window.__zeusInicioFala) window.__zeusInicioFala = Date.now();
        try { window.webkit.messageHandlers.zeus.postMessage({acao:'falar', texto:f}); } catch(e) {}
      }
      function frases(t) {
        return String(t || '').match(/[^.!?]+[.!?]+/g) || [];
      }
      window.__zeusFalarNativo = function(t, v) { frases(t).forEach(enviar); };
      window.__zeusCalarNativo = function() {
        faladas = {};
        try { window.webkit.messageHandlers.zeus.postMessage({acao:'calar'}); } catch(e) {}
      };
      if (window.speechSynthesis) {
        speechSynthesis.speak = function(u) { enviar(u && u.text); };
        speechSynthesis.cancel = function() { window.__zeusCalarNativo(); };
      }
      function varrer() {
        var ms = document.querySelectorAll('#chat .msg');
        if (!ms.length) return;
        var m = ms[ms.length - 1];
        if (/(eu|user|voce)/i.test(m.className || '')) return;
        frases(m.innerText || '').forEach(enviar);
      }
      new MutationObserver(varrer).observe(document.documentElement,
        {childList:true, subtree:true, characterData:true});
    })();
    """
}

import WebKit

// Voz nativa em streaming: cada frase completa que aparece no chat
// (ou que a previa tentaria falar) vai na hora para a voz nativa do
// iPhone, sem esperar a resposta inteira e sem duplicar a voz da previa.
// Interromper: tocar no microfone (ouvir) cala a fala (barge-in ja existente).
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
        return String(t || '').match(/[^.!?\u2026\n]+[.!?\u2026]+/g) || [];
      }
      // A previa chamando falar: quebra em frases e envia ja, deduplicado.
      window.__zeusFalarNativo = function(t, v) { frases(t).forEach(enviar); };
      // Nunca duplicar: speechSynthesis da previa e redirecionado p/ nativa.
      if (window.speechSynthesis) {
        speechSynthesis.speak = function(u) { enviar(u && u.text); };
        speechSynthesis.cancel = function() {
          if (window.__zeusCalarNativo) window.__zeusCalarNativo();
        };
      }
      // Texto em streaming: observa a ultima mensagem do chat e fala
      // cada frase assim que ela se completa na tela.
      function varrer() {
        var ms = document.querySelectorAll('#chat .msg');
        if (!ms.length) return;
        var m = ms[ms.length - 1];
        if (/\b(eu|user|voce)\b/i.test(m.className || '')) return;
        frases(m.innerText || '').forEach(enviar);
      }
      new MutationObserver(varrer).observe(document.documentElement,
        {childList:true, subtree:true, characterData:true});
    })();
    """
}

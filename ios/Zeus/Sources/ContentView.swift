import SwiftUI
import WebKit

/// Interface aprovada da prévia `zeus-novo-previa` embutida em WKWebView
/// (avatar, chat, menu, trade, Spotify/conectores exatamente como Danilo
/// aprovou), com ponte para a voz nativa: telefone/microfone da prévia
/// chamam VozZeus (escuta em segundo plano + TTS grave) e as falas voltam
/// como balões na conversa da prévia.
struct ContentView: View {
    @EnvironmentObject var voz: VozZeus
    var body: some View {
        PreviaZeus(voz: voz).ignoresSafeArea()
    }
}

struct PreviaZeus: UIViewRepresentable {
    let voz: VozZeus

    func makeCoordinator() -> Coordinator { Coordinator(voz: voz) }

    func makeUIView(context: Context) -> WKWebView {
        let config = WKWebViewConfiguration()
        config.allowsInlineMediaPlayback = true
        config.mediaTypesRequiringUserActionForPlayback = []
        let ponte = WKUserScript(source: Self.scriptPonte,
                                 injectionTime: .atDocumentEnd,
                                 forMainFrameOnly: true)
        config.userContentController.addUserScript(ponte)
        config.userContentController.add(context.coordinator, name: "zeus")
        let web = WKWebView(frame: .zero, configuration: config)
        web.isOpaque = false
        web.backgroundColor = .black
        web.scrollView.bounces = false
        context.coordinator.web = web
        voz.aoOuvir = { [weak web] texto in
            web?.evaluateJavaScript(
                "window.zeusNativo && zeusNativo('me', \(Self.js(texto)))")
        }
        voz.aoResponder = { [weak web] texto in
            web?.evaluateJavaScript(
                "window.zeusNativo && zeusNativo('zeus', \(Self.js(texto)))")
        }
        if let url = Bundle.main.url(forResource: "index",
                                     withExtension: "html",
                                     subdirectory: "preview")
            ?? Bundle.main.url(forResource: "index", withExtension: "html") {
            web.loadFileURL(url, allowingReadAccessTo: url.deletingLastPathComponent())
        }
        return web
    }

    func updateUIView(_ web: WKWebView, context: Context) {}

    static func js(_ texto: String) -> String {
        let dados = try? JSONSerialization.data(withJSONObject: [texto])
        let json = dados.flatMap { String(data: $0, encoding: .utf8) } ?? "[\"\"]"
        return String(json.dropFirst().dropLast())
    }

    /// Ponte JS: telefone/microfone viram voz nativa; balões nativos entram
    /// no chat da prévia com as mesmas classes (msg me / msg zeus).
    static let scriptPonte = """
    (function(){
      function avisar(acao, texto){
        try{ window.webkit.messageHandlers.zeus.postMessage(
          {acao: acao, texto: texto || ''}); }catch(e){}
      }
      ['phoneBtn','micBtn'].forEach(function(id){
        var b = document.getElementById(id);
        if(!b) return;
        b.addEventListener('click', function(e){
          e.preventDefault(); e.stopImmediatePropagation();
          avisar('ouvir');
        }, true);
      });
      var form = document.getElementById('composer');
      if(form) form.addEventListener('submit', function(){
        var i = document.getElementById('input');
        if(i && i.value.trim()) avisar('enviar', i.value.trim());
      }, true);
      window.zeusNativo = function(quem, texto){
        var chat = document.getElementById('chat');
        if(!chat || !texto) return;
        var d = document.createElement('div');
        d.className = 'msg ' + quem; d.textContent = texto;
        chat.appendChild(d); chat.scrollTop = chat.scrollHeight;
      };
    })();
    """

    final class Coordinator: NSObject, WKScriptMessageHandler {
        let voz: VozZeus
        weak var web: WKWebView?
        init(voz: VozZeus) { self.voz = voz }
        func userContentController(_ controller: WKUserContentController,
                                   didReceive message: WKScriptMessage) {
            guard let corpo = message.body as? [String: Any],
                  let acao = corpo["acao"] as? String else { return }
            Task { @MainActor in
                switch acao {
                case "ouvir": voz.alternar()
                case "enviar":
                    if let texto = corpo["texto"] as? String, !voz.endpoint.isEmpty {
                        voz.enviar(texto: texto)
                    }
                default: break
                }
            }
        }
    }
}

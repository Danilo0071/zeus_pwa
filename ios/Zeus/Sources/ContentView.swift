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
        // Voz nativa manda: flag antes de qualquer script da previa,
        // cerebro e a previa (respondTo/reply); nativo so ouve/fala.
        let flag = WKUserScript(source: "window.__zeusVozNativa=true;",
                                injectionTime: .atDocumentStart,
                                forMainFrameOnly: true)
        config.userContentController.addUserScript(flag)
        let ponte = WKUserScript(source: Self.scriptPonte,
                                 injectionTime: .atDocumentEnd,
                                 forMainFrameOnly: true)
        config.userContentController.addUserScript(ponte)
        config.userContentController.addUserScript(WKUserScript(source:StreamingVoz.script,injectionTime:.atDocumentEnd,forMainFrameOnly:true))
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
        voz.aoTerminarFala = { [weak web] in
            web?.evaluateJavaScript(
                "window.__zeusFimFala && __zeusFimFala()")
        }
        web.navigationDelegate = context.coordinator
        // Interface remota (GitHub Pages): ajustes sem cabo/reinstalar.
        // Cache do WKWebView + fallback para a cópia local se falhar.
        if let remoto = URL(string:
            "https://danilo0071.github.io/zeus_pwa/zeus-previa.html") {
            var req = URLRequest(url: remoto,
                                 cachePolicy: .reloadRevalidatingCacheData,
                                 timeoutInterval: 8)
            req.setValue("no-cache", forHTTPHeaderField: "Cache-Control")
            web.load(req)
        } else {
            context.coordinator.carregarLocal(web)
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
      /* Composer NAO intercepta: submit cai no respondTo da previa,
         igual a previa perfeita. Servidor nao e o cerebro. */
      window.__zeusFalarNativox = function(texto, volume, bravo){
        try{ window.webkit.messageHandlers.zeus.postMessage(
          {acao: 'falar', texto: texto || '',
           volume: volume || 1, bravo: !!bravo}); }catch(e){}
      };
      window.__zeusCalaraio = function(){
        try{ window.webkit.messageHandlers.zeus.postMessage(
          {acao: 'calar', texto: ''}); }catch(e){}
      };
      window.zeusNativo = function(quem, texto){
        var chat = document.getElementById('chat');
        if(!chat || !texto) return;
        var d = document.createElement('div');
        d.className = 'msg ' + quem; d.textContent = texto;
        chat.appendChild(d); chat.scrollTop = chat.scrollHeight;
      };
    })();
    """

    final class Coordinator: NSObject, WKScriptMessageHandler,
                             WKNavigationDelegate {
        func carregarLocal(_ web: WKWebView) {
            if let url = Bundle.main.url(forResource: "preview",
                                         withExtension: "html") {
                web.loadFileURL(url, allowingReadAccessTo:
                                url.deletingLastPathComponent())
            }
        }
        func webView(_ webView: WKWebView,
                     didFailProvisionalNavigation navigation: WKNavigation!,
                     withError error: Error) { carregarLocal(webView) }
        func webView(_ webView: WKWebView, didFail navigation: WKNavigation!,
                     withError error: Error) { carregarLocal(webView) }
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
                case "falar":
                    if let texto = corpo["texto"] as? String {
                        let vol = (corpo["volume"] as? NSNumber)?.floatValue ?? 1
                        voz.falar(texto: texto, volume: vol,
                                  bravo: corpo["bravo"] as? Bool ?? false)
                    }
                case "calar": voz.calar()
                default: break
                }
            }
        }
    }
}

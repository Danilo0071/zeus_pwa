import AVFoundation
import Speech
import SwiftUI

/// Voz em segundo plano: AVAudioSession playAndRecord + background mode `audio`
/// (declarado no Info.plist via project.yml) mantém microfone/TTS com tela fechada.
/// Wake word "Zeus": só despacha o comando depois da palavra de ativação.
@MainActor
final class VozZeus: NSObject, ObservableObject, SFSpeechRecognizerDelegate {
    @Published var ouvindo = false
    @Published var transcricao = ""
    @Published var resposta = ""
    @Published var estado = "ocioso" // ocioso|ouvindo|falando|trabalhando
    /// Ponte com a prévia em WKWebView: balões na conversa aprovada.
    var aoOuvir: ((String) -> Void)?
    var aoResponder: ((String) -> Void)?

    private let reconhecedor = SFSpeechRecognizer(locale: Locale(identifier: "pt-BR"))
    private var pedido: SFSpeechAudioBufferRecognitionRequest?
    private var tarefa: SFSpeechRecognitionTask?
    private let motor = AVAudioEngine()
    private let sintetizador = AVSpeechSynthesizer()
    private var timerSilencio: Timer?
    /// Volume da voz do Zeus: maximo por padrao, comando de voz ajusta e persiste.
    var volumeVoz: Float {
        get { let v = UserDefaults.standard.float(forKey: "zeus_volume_voz"); return v > 0 ? min(v, 1) : 1 }
        set { UserDefaults.standard.set(min(max(newValue, 0.1), 1), forKey: "zeus_volume_voz") }
    }

    /// Endpoint do Zeus configurável pelo Danilo (sem segredo no código).
    var endpoint: String {
        get { UserDefaults.standard.string(forKey: "zeus_endpoint") ?? "" }
        set { UserDefaults.standard.set(newValue, forKey: "zeus_endpoint") }
    }

    func alternar() { ouvindo ? parar() : iniciar() }

    func iniciar() {
        sintetizador.stopSpeaking(at: .immediate) // barge-in: cala e escuta
        SFSpeechRecognizer.requestAuthorization { [weak self] status in
            guard status == .authorized else { return }
            Task { @MainActor in self?.comecarCaptura() }
        }
    }

    private func comecarCaptura() {
        let sessao = AVAudioSession.sharedInstance()
        try? sessao.setCategory(.playAndRecord, mode: .default,
                                options: [.defaultToSpeaker, .allowBluetooth, .mixWithOthers])
        try? sessao.setActive(true, options: .notifyOthersOnDeactivation)
        try? sessao.overrideOutputAudioPort(.speaker)

        pedido = SFSpeechAudioBufferRecognitionRequest()
        pedido?.shouldReportPartialResults = true
        let entrada = motor.inputNode
        entrada.removeTap(onBus: 0)
        entrada.installTap(onBus: 0, bufferSize: 1024, format: entrada.outputFormat(forBus: 0)) { [weak self] buffer, _ in
            self?.pedido?.append(buffer)
        }
        motor.prepare(); try? motor.start()
        ouvindo = true; estado = "ouvindo"

        tarefa = reconhecedor?.recognitionTask(with: pedido!) { [weak self] resultado, erro in
            guard let self else { return }
            if let texto = resultado?.bestTranscription.formattedString {
                Task { @MainActor in self.recebeu(texto) }
            }
            if erro != nil { Task { @MainActor in self.reiniciarSeAtivo() } }
        }
    }

    private func recebeu(_ texto: String) {
        transcricao = texto
        timerSilencio?.invalidate()
        timerSilencio = Timer.scheduledTimer(withTimeInterval: 1.6, repeats: false) { [weak self] _ in
            Task { @MainActor in self?.despacharSeWakeWord() }
        }
    }

    private func despacharSeWakeWord() {
        let t = transcricao.lowercased()
        guard let faixa = t.range(of: "zeus") else { transcricao = ""; return }
        let comando = String(t[faixa.upperBound...]).trimmingCharacters(in: .whitespacesAndNewlines)
        transcricao = ""
        if !comando.isEmpty { aoOuvir?(comando) }
        guard !comando.isEmpty else { return }
        // VOZ UNICA: quem responde/fala e a previa (clipe Jarvis ou
        // servidor /tts). Nativo so transcreve; nada de segunda voz
        // por cima (fallback/volume) — era o erro ouvido pelo Danilo.
        estado = "trabalhando"
    }

    /// Texto digitado na barra inferior / menu (Spotify, teste de chave).
    func enviar(texto: String) {
        transcricao = texto
        estado = "trabalhando"
        aoOuvir?(texto) // previa responde na voz unica Jarvis
    }

    private func enviar(_ comando: String) async {
        guard let url = URL(string: endpoint), !endpoint.isEmpty else {
            falar("Ouvi: \(comando). Configure o endereço do Zeus no app para eu responder completo.")
            return
        }
        var req = URLRequest(url: url, timeoutInterval: 15) // prazo: request sem prazo travava a tela
        req.httpMethod = "POST"
        req.setValue("application/json", forHTTPHeaderField: "Content-Type")
        req.httpBody = try? JSONSerialization.data(withJSONObject: ["texto": comando, "origem": "ios-sidestore"])
        if let (dados, _) = try? await URLSession.shared.data(for: req),
           let obj = try? JSONSerialization.jsonObject(with: dados) as? [String: Any],
           let texto = (obj["resposta"] as? String) ?? (obj["texto"] as? String) {
            resposta = texto; falar(texto)
        } else {
            falar("Ouvi, Danilo, mas o Zeus não respondeu agora.")
        }
    }

    /// "aumenta/baixa o volume" por voz: ajusta e confirma ja no volume novo.
    @discardableResult
    func ajustarVolumeSePedido(_ texto: String) -> Bool {
        let t = texto.lowercased()
        guard t.contains("volume") else { return false }
        if t.contains("aument") || t.contains("mais alto") || t.contains("maximo") || t.contains("máximo") {
            volumeVoz = min(volumeVoz + 0.25, 1)
        } else if t.contains("baix") || t.contains("diminu") || t.contains("mais baixo") {
            volumeVoz = max(volumeVoz - 0.25, 0.1)
        } else { return false }
        falar("Volume em \(Int(volumeVoz * 100)) por cento.")
        return true
    }

    /// Voz principal grave (equivalente ao print): pt-BR, pitch baixo, ritmo calmo.
    func falar(_ texto: String) {
        estado = "falando"
        resposta = texto
        aoResponder?(texto)
        let fala = AVSpeechUtterance(string: texto)
        let homens = ["felipe", "antonio", "antônio", "daniel", "ricardo",
                      "joao", "joão", "lucas", "thiago", "fernando"]
        let vozHomem = AVSpeechSynthesisVoice.speechVoices().first { voz in
            voz.language.hasPrefix("pt")
                && homens.contains(where: { nome in
                    voz.name.lowercased().contains(nome) })
        }
        guard let vozHomem else { return } // sem homem pt: silencio, nunca feminina
        fala.voice = vozHomem
        fala.pitchMultiplier = 0.72
        fala.rate = 0.46
        fala.volume = volumeVoz // maximo (1.0) por padrao, sem distorcer
        sintetizador.speak(fala)
        estado = ouvindo ? "ouvindo" : "ocioso"
    }

    func parar() {
        tarefa?.cancel(); motor.stop()
        motor.inputNode.removeTap(onBus: 0)
        pedido?.endAudio(); pedido = nil; tarefa = nil
        ouvindo = false; estado = "ocioso"
    }

    private func reiniciarSeAtivo() {
        guard ouvindo else { return }
        parar(); ouvindo = true
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.6) { [weak self] in self?.comecarCaptura() }
    }
}

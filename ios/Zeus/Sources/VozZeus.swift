import AVFoundation
import Speech
import SwiftUI

/// Voz nativa (sugestao do Danilo, 30/12): reconhecimento no iPhone
/// (SFSpeechRecognizer pt-BR, on-device quando o aparelho suporta) e
/// fala no iPhone (AVSpeechSynthesizer pt-BR, voz unica masculina
/// grave). Servidor entrega a resposta em frases (streaming NDJSON
/// /conversa/frases): a primeira frase ja fala, sem esperar TTS de
/// servidor. Fim de fala: resultado final despacha na hora; parcial
/// estavel 900 ms (1,4 s se frase curta). Barge-in: tocar microfone
/// cala a fala e cancela o stream na hora. A previa (WKWebView) so
/// mostra baloes: quem fala e esta classe, uma voz so.
@MainActor
final class VozZeus: NSObject, ObservableObject, SFSpeechRecognizerDelegate,
                     AVSpeechSynthesizerDelegate {
    @Published var ouvindo = false
    @Published var transcricao = ""
    @Published var resposta = ""
    @Published var estado = "ocioso" // ocioso|ouvindo|falando|trabalhando
    var aoOuvir: ((String) -> Void)?
    var aoResponder: ((String) -> Void)?

    private let reconhecedor = SFSpeechRecognizer(locale: Locale(identifier: "pt-BR"))
    private var pedido: SFSpeechAudioBufferRecognitionRequest?
    private var tarefa: SFSpeechRecognitionTask?
    private let motor = AVAudioEngine()
    private let sintetizador = AVSpeechSynthesizer()
    private var timerSilencio: Timer?
    private var ultimaParcial = ""
    private var streamTask: Task<Void, Never>?
    private var geracao = 0 // barge-in invalida stream/fala anterior
    private lazy var vozUnica: AVSpeechSynthesisVoice? = Self.escolherVozUnica()

    var volumeVoz: Float {
        get { let v = UserDefaults.standard.float(forKey: "zeus_volume_voz"); return v > 0 ? min(v, 1) : 1 }
        set { UserDefaults.standard.set(min(max(newValue, 0.1), 1), forKey: "zeus_volume_voz") }
    }
    /// Servidor pareado: ponte entrega url+token da previa (localStorage).
    var servidor: String {
        get { UserDefaults.standard.string(forKey: "zeus_servidor") ?? "" }
        set { UserDefaults.standard.set(newValue, forKey: "zeus_servidor") }
    }
    var token: String {
        get { UserDefaults.standard.string(forKey: "zeus_token") ?? "" }
        set { UserDefaults.standard.set(newValue, forKey: "zeus_token") }
    }

    override init() {
        super.init()
        sintetizador.delegate = self
    }

    static func escolherVozUnica() -> AVSpeechSynthesisVoice? {
        let homens = ["felipe", "antonio", "antônio", "daniel", "ricardo",
                      "joao", "joão", "lucas", "thiago", "fernando"]
        let candidatas = AVSpeechSynthesisVoice.speechVoices().filter { voz in
            voz.language.hasPrefix("pt")
                && homens.contains(where: { voz.name.lowercased().contains($0) })
        }
        return candidatas.max { a, b in
            func pontos(_ v: AVSpeechSynthesisVoice) -> Int {
                (v.language == "pt-BR" ? 40 : 20)
                    + (v.quality == .premium ? 15 : v.quality == .enhanced ? 10 : 0)
            }
            return pontos(a) < pontos(b)
        } // nil = sem homem pt: silencio + texto, nunca segunda voz
    }

    func alternar() { ouvindo ? parar() : iniciar() }

    /// Barge-in: cala, cancela stream e escuta. Tambem e o inicio.
    func iniciar() {
        geracao += 1
        streamTask?.cancel(); streamTask = nil
        sintetizador.stopSpeaking(at: .immediate)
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
        if reconhecedor?.supportsOnDeviceRecognition == true {
            pedido?.requiresOnDeviceRecognition = true // rapido, sem rede
        }
        pedido?.contextualStrings = ["Zeus", "Danilo", "Ipatinga", "Elaine",
                                     "Spotify", "trade", "temperatura"]
        let entrada = motor.inputNode
        entrada.removeTap(onBus: 0)
        entrada.installTap(onBus: 0, bufferSize: 1024,
                           format: entrada.outputFormat(forBus: 0)) { [weak self] buffer, _ in
            self?.pedido?.append(buffer)
        }
        motor.prepare(); try? motor.start()
        ouvindo = true; estado = "ouvindo"; ultimaParcial = ""

        tarefa = reconhecedor?.recognitionTask(with: pedido!) { [weak self] resultado, erro in
            guard let self else { return }
            if let resultado {
                let texto = resultado.bestTranscription.formattedString
                let final = resultado.isFinal
                Task { @MainActor in self.recebeu(texto, final: final) }
            }
            if erro != nil { Task { @MainActor in self.reiniciarSeAtivo() } }
        }
    }

    private func recebeu(_ texto: String, final: Bool) {
        transcricao = texto
        if final { despachar(); return } // fim de fala do reconhecedor
        guard texto != ultimaParcial else { return }
        ultimaParcial = texto
        timerSilencio?.invalidate()
        let palavras = texto.split(separator: " ").count
        let espera = palavras >= 3 ? 0.9 : 1.4 // espelho de fim_de_fala()
        timerSilencio = Timer.scheduledTimer(withTimeInterval: espera,
                                             repeats: false) { [weak self] _ in
            Task { @MainActor in self?.despachar() }
        }
    }

    private func despachar() {
        timerSilencio?.invalidate()
        var comando = transcricao.trimmingCharacters(in: .whitespacesAndNewlines)
        transcricao = ""; ultimaParcial = ""
        // Wake word opcional: tocou no microfone, fala direto.
        if comando.lowercased().hasPrefix("zeus") {
            comando = String(comando.dropFirst(4))
                .trimmingCharacters(in: CharacterSet(charactersIn: " ,.!"))
        }
        guard !comando.isEmpty else { return }
        aoOuvir?(comando)
        if ajustarVolumeSePedido(comando) { return }
        estado = "trabalhando"
        let minha = geracao
        streamTask = Task { await self.perguntarStreaming(comando, geracao: minha) }
    }

    /// Texto digitado: mesmo caminho, mesma voz unica.
    func enviar(texto: String) {
        aoOuvir?(texto)
        if ajustarVolumeSePedido(texto) { return }
        estado = "trabalhando"
        geracao += 1
        let minha = geracao
        streamTask = Task { await self.perguntarStreaming(texto, geracao: minha) }
    }

    /// POST /conversa/frases: NDJSON linha a linha, fala cada frase
    /// assim que chega (fila do AVSpeechSynthesizer).
    private func perguntarStreaming(_ comando: String, geracao minha: Int) async {
        let base = servidor.trimmingCharacters(in: CharacterSet(charactersIn: "/"))
        guard !base.isEmpty, let url = URL(string: base + "/conversa/frases") else {
            falarFrase("Servidor do Zeus nao pareado ainda, Danilo.")
            return
        }
        var req = URLRequest(url: url, timeoutInterval: 30)
        req.httpMethod = "POST"
        req.setValue("application/json", forHTTPHeaderField: "Content-Type")
        if !token.isEmpty { req.setValue(token, forHTTPHeaderField: "X-Zeus-Token") }
        req.httpBody = try? JSONSerialization.data(
            withJSONObject: ["texto": comando, "origem": "ios-nativo-voz"])
        do {
            let (bytes, resp) = try await URLSession.shared.bytes(for: req)
            guard (resp as? HTTPURLResponse)?.statusCode == 200 else {
                falarFrase("O Zeus nao respondeu agora, Danilo."); return
            }
            for try await linha in bytes.lines {
                if minha != geracao || Task.isCancelled { return } // barge-in
                guard let dados = linha.data(using: .utf8),
                      let ev = try? JSONSerialization.jsonObject(with: dados) as? [String: Any]
                else { continue }
                switch ev["tipo"] as? String {
                case "frase":
                    if let frase = ev["frase"] as? String { falarFrase(frase) }
                case "fim":
                    if let texto = ev["resposta"] as? String {
                        resposta = texto; aoResponder?(texto)
                    }
                default: break // inicio: so confirma que pegou
                }
            }
        } catch {
            if minha == geracao && !Task.isCancelled {
                falarFrase("Perdi a conexao com o Zeus, Danilo.")
            }
        }
    }

    @discardableResult
    func ajustarVolumeSePedido(_ texto: String) -> Bool {
        let t = texto.lowercased()
        guard t.contains("volume") else { return false }
        if t.contains("aument") || t.contains("mais alto") || t.contains("maximo") || t.contains("máximo") {
            volumeVoz = min(volumeVoz + 0.25, 1)
        } else if t.contains("baix") || t.contains("diminu") || t.contains("mais baixo") {
            volumeVoz = max(volumeVoz - 0.25, 0.1)
        } else { return false }
        falarFrase("Volume em \(Int(volumeVoz * 100)) por cento.")
        return true
    }

    func falarFrase(_ texto: String) {
        guard let vozUnica else { return } // sem homem pt: silencio
        estado = "falando"
        let fala = AVSpeechUtterance(string: texto)
        fala.voice = vozUnica
        fala.pitchMultiplier = 0.72
        fala.rate = 0.46
        fala.volume = volumeVoz
        sintetizador.speak(fala) // fila: frases em sequencia, sem buraco
    }

    nonisolated func speechSynthesizer(_ sintetizador: AVSpeechSynthesizer,
                                       didFinish utterance: AVSpeechUtterance) {
        Task { @MainActor in
            if !sintetizador.isSpeaking {
                self.estado = self.ouvindo ? "ouvindo" : "ocioso"
            }
        }
    }

    func parar() {
        geracao += 1
        streamTask?.cancel(); streamTask = nil
        sintetizador.stopSpeaking(at: .immediate)
        tarefa?.cancel(); motor.stop()
        motor.inputNode.removeTap(onBus: 0)
        pedido?.endAudio(); pedido = nil; tarefa = nil
        ouvindo = false; estado = "ocioso"
    }

    private func reiniciarSeAtivo() {
        guard ouvindo else { return }
        parar(); ouvindo = true
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.6) { [weak self] in
            self?.comecarCaptura()
        }
    }
}

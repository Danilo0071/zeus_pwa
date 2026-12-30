import AVFoundation
import Speech
import SwiftUI

/// Voz nativa iPhone + cerebro da previa perfeita (Danilo 30/12):
/// SFSpeechRecognizer transcreve -> respondTo/reply da previa pensa
/// e responde igual ao aprovado -> AVSpeechSynthesizer pt-BR voz
/// unica masculina grave fala o texto pronto, frase a frase.
/// Servidor NAO e o cerebro. Barge-in: tocar microfone cala e ouve.
@MainActor
final class VozZeus: NSObject, ObservableObject, SFSpeechRecognizerDelegate,
                     AVSpeechSynthesizerDelegate {
    @Published var ouvindo = false
    @Published var transcricao = ""
    @Published var resposta = ""
    @Published var estado = "ocioso" // ocioso|ouvindo|falando|trabalhando
    var aoOuvir: ((String) -> Void)?
    var aoResponder: ((String) -> Void)?
    var aoTerminarFala: (() -> Void)?

    private let reconhecedor = SFSpeechRecognizer(locale: Locale(identifier: "pt-BR"))
    private var pedido: SFSpeechAudioBufferRecognitionRequest?
    private var tarefa: SFSpeechRecognitionTask?
    private let motor = AVAudioEngine()
    private let sintetizador = AVSpeechSynthesizer()
    private var timerSilencio: Timer?
    private var ultimaParcial = ""
    private var geracao = 0 // barge-in invalida stream/fala anterior
    private lazy var vozUnica: AVSpeechSynthesisVoice? = Self.escolherVozUnica()

    var volumeVoz: Float {
        get { let v = UserDefaults.standard.float(forKey: "zeus_volume_voz"); return v > 0 ? min(v, 1) : 1 }
        set { UserDefaults.standard.set(min(max(newValue, 0.1), 1), forKey: "zeus_volume_voz") }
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
        // Padrao previa perfeita: transcricao cai no respondTo da
        // previa, que pensa/responde igual ao aprovado. Nativo nao
        // manda pra servidor nem inventa resposta.
        estado = "trabalhando"
        aoOuvir?(comando)
    }

    /// Fala o texto PRONTO da previa, frase a frase na fila nativa.
    func falar(texto: String, volume: Float = 1, bravo: Bool = false) {
        volumeVoz = min(max(volume, 0.1), 1)
        var resto = texto
        while resto.count > 120 {
            let corte = resto.prefix(120).lastIndex(of: ".")
                ?? resto.prefix(120).lastIndex(of: " ")
            guard let corte else { break }
            falarFrase(String(resto[...corte]).trimmingCharacters(in: .whitespaces),
                       bravo: bravo)
            resto = String(resto[resto.index(after: corte)...])
                .trimmingCharacters(in: .whitespaces)
        }
        if !resto.isEmpty { falarFrase(resto, bravo: bravo) }
    }

    func calar() { sintetizador.stopSpeaking(at: .immediate) }

    func falarFrase(_ texto: String, bravo: Bool = false) {
        guard let vozUnica else { return } // sem homem pt: silencio
        estado = "falando"
        let fala = AVSpeechUtterance(string: texto)
        fala.voice = vozUnica
        fala.pitchMultiplier = bravo ? 0.55 : 0.72
        fala.rate = bravo ? 0.52 : 0.46
        fala.volume = volumeVoz
        sintetizador.speak(fala) // fila: frases em sequencia, sem buraco
    }

    nonisolated func speechSynthesizer(_ sintetizador: AVSpeechSynthesizer,
                                       didFinish utterance: AVSpeechUtterance) {
        Task { @MainActor in
            if !sintetizador.isSpeaking {
                self.estado = self.ouvindo ? "ouvindo" : "ocioso"
                self.aoTerminarFala?() // previa fecha speaking/afterSpeak
            }
        }
    }

    func parar() {
        geracao += 1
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

// Volume pedido por voz: nativo so ouve/fala, previa pensa (respondTo).
func ajustarVolumeSePedido(_ texto: String) {
    let t = texto.lowercased()
    if t.contains("volume") || t.contains("alto") || t.contains("baixo") {
        try? AVAudioSession.sharedInstance().overrideOutputAudioPort(.speaker)
    }
}

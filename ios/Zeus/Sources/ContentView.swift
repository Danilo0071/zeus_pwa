import SwiftUI

struct ContentView: View {
    @EnvironmentObject var voz: VozZeus
    @State private var endpoint = ""
    var body: some View {
        VStack(spacing: 24) {
            Text("⚡").font(.system(size: 72))
            Text("Zeus").font(.largeTitle.bold())
            Text(voz.estado).foregroundStyle(.secondary)
            if !voz.transcricao.isEmpty { Text(voz.transcricao).multilineTextAlignment(.center) }
            if !voz.resposta.isEmpty { Text(voz.resposta).multilineTextAlignment(.center) }
            Button(voz.ouvindo ? "⏹ Parar de ouvir" : "📞 Conversar por voz") { voz.alternar() }
                .buttonStyle(.borderedProminent).font(.title3)
            Text("Diga “Zeus” e o comando. Pode fechar a tela: ele continua ouvindo.")
                .font(.footnote).foregroundStyle(.secondary).multilineTextAlignment(.center)
            TextField("Endereço do Zeus (opcional)", text: $endpoint)
                .textFieldStyle(.roundedBorder).autocapitalization(.none)
                .onSubmit { voz.endpoint = endpoint }
        }
        .padding()
        .onAppear { endpoint = voz.endpoint }
    }
}

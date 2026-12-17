import SwiftUI

/// Interface cópia Muse (Danilo 17/12): botõezinhos embaixo, lateral
/// com dois pontinhos (..), comando de voz. Nos dois pontinhos só
/// Spotify + teste de chave. Sem o monte de interface antiga.
struct ContentView: View {
    @EnvironmentObject var voz: VozZeus
    @State private var texto = ""
    @State private var menuAberto = false
    @State private var endpoint = ""

    var body: some View {
        ZStack(alignment: .leading) {
            VStack(spacing: 16) {
                Spacer()
                Text("⚡").font(.system(size: 72))
                Text("Zeus").font(.largeTitle.bold())
                Text(voz.estado).foregroundStyle(.secondary)
                if !voz.transcricao.isEmpty {
                    Text("Você: \(voz.transcricao)").multilineTextAlignment(.center)
                }
                if !voz.resposta.isEmpty {
                    Text("Zeus: \(voz.resposta)").multilineTextAlignment(.center)
                }
                Spacer()
                barraInferior
            }
            .padding()
            if menuAberto {
                Color.black.opacity(0.45).ignoresSafeArea()
                    .onTapGesture { menuAberto = false }
                lateral.transition(.move(edge: .leading))
            }
        }
        .animation(.easeInOut(duration: 0.28), value: menuAberto)
        .onAppear { endpoint = voz.endpoint }
    }

    private var lateral: some View {
        VStack(alignment: .leading, spacing: 16) {
            Text("⚡").font(.system(size: 56))
            Text("Zeus").font(.title.bold())
            Text("Seu agente, Danilo.").foregroundStyle(.secondary)
            Button {
                if let url = URL(string: "https://open.spotify.com/") {
                    UIApplication.shared.open(url)
                }
            } label: {
                Label("Spotify", systemImage: "music.note")
                    .frame(maxWidth: .infinity, alignment: .leading)
            }.buttonStyle(.bordered)
            Button {
                menuAberto = false
                voz.enviar(texto: "teste de chave")
            } label: {
                Label("Teste de chave", systemImage: "key")
                    .frame(maxWidth: .infinity, alignment: .leading)
            }.buttonStyle(.bordered)
            TextField("Endereço do Zeus (opcional)", text: $endpoint)
                .textFieldStyle(.roundedBorder).autocapitalization(.none)
                .onSubmit { voz.endpoint = endpoint }
            Spacer()
        }
        .padding().frame(width: 300)
        .background(Color(.secondarySystemBackground))
    }

    private var barraInferior: some View {
        HStack(spacing: 8) {
            Button { menuAberto = true } label: {
                Image(systemName: "ellipsis.vertical")
            }.accessibilityLabel("Menu lateral")
            TextField("Fale com o Zeus…", text: $texto)
                .textFieldStyle(.roundedBorder).onSubmit(enviar)
            Button { voz.alternar() } label: {
                Image(systemName: voz.ouvindo ? "mic.fill" : "mic")
            }.accessibilityLabel("Comando de voz")
            Button { voz.alternar() } label: {
                Image(systemName: voz.ouvindo ? "phone.down.fill" : "phone.fill")
            }.accessibilityLabel("Conversar por voz")
            Button(action: enviar) {
                Image(systemName: "arrow.up.circle.fill").font(.title2)
            }.accessibilityLabel("Enviar")
        }
        .padding(8).background(.ultraThinMaterial, in: Capsule())
    }

    private func enviar() {
        let t = texto.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !t.isEmpty else { return }
        texto = ""; voz.enviar(texto: t)
    }
}

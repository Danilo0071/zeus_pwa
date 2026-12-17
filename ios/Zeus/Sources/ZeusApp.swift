import SwiftUI

@main
struct ZeusApp: App {
    @StateObject private var voz = VozZeus()
    var body: some Scene {
        WindowGroup { ContentView().environmentObject(voz) }
    }
}

import pathlib, re, unittest
R = pathlib.Path(__file__).resolve().parents[1]
PRE = (R/"ios/Zeus/Sources/preview.html").read_text()
CV = (R/"ios/Zeus/Sources/ContentView.swift").read_text()
VZ = (R/"ios/Zeus/Sources/VozZeus.swift").read_text()

class PreviaPadrao(unittest.TestCase):
    def test_cerebro_e_previa_nao_servidor(self):
        # guard que desligava o cerebro saiu
        self.assertNotIn("previa so balao", PRE)
        # nativo 'me' cai no respondTo da previa
        self.assertIn("window.__zeusTest.respondTo(texto)", PRE)
        # composer nao intercepta pro nativo/servidor
        self.assertNotIn("avisar('enviar'", CV)
        self.assertNotIn("perguntarStreaming", VZ)
        self.assertNotIn("/conversa", VZ)
        self.assertIn("aoOuvir?(comando)", VZ)
    def test_so_voz_nativa_fala(self):
        # speak() desvia pro nativo ANTES dos clipes
        self.assertLess(PRE.index("__zeusFalarNativo(clean"),
                        PRE.index("if(clips){", PRE.index("__zeusFalarNativo(clean")))
        self.assertIn("AVSpeechSynthesizer", VZ)
        self.assertIn("SFSpeechRecognizer", VZ)
        self.assertIn("func calar()", VZ)  # barge-in
        self.assertIn("__zeusCalarNativo", PRE)
        self.assertIn("aoTerminarFala", VZ)
    def test_generico_exato_previa_perfeita(self):
        for s in ["Entendi, Danilo. E aí, o que você quer que eu faça com isso?",
                  "Aham, tô acompanhando. Continua, me conta mais.",
                  "Boa. Me fala mais que eu vou junto contigo nessa."]:
            self.assertIn(s, PRE)
        self.assertNotIn("Pra eu não chutar", PRE)
    def test_reply_previa_intacto(self):
        for s in ["function respondTo(", "function reply(", "fetchClima",
                  "fetchPesquisa", "fetchNoticias", "calcCientifica"]:
            self.assertIn(s, PRE)
    def test_swift_chaves_balanceadas(self):
        for t in (CV, VZ):
            self.assertEqual(t.count("{"), t.count("}"))

if __name__ == "__main__":
    unittest.main()

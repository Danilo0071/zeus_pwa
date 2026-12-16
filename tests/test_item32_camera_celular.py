import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from agentes import zeus_camera_celular as cel

RAIZ = os.path.join(os.path.dirname(__file__), "..")


class TestCameraCelular(unittest.TestCase):
    def test_gatilho_especifico_nao_confunde_ip(self):
        self.assertTrue(cel.eh_camera_celular("abre a câmera do celular"))
        self.assertTrue(cel.eh_camera_celular("mostra a camera frontal"))
        self.assertTrue(cel.eh_camera_celular("usa a câmera traseira"))
        self.assertFalse(cel.eh_camera_celular("abre a câmera IP pelo Tailscale"))
        self.assertIsNone(cel.responder("qual o saldo do trade?"))

    def test_lado_padrao_e_pedido(self):
        self.assertEqual(cel.lado_camera("traseira"), "environment")
        self.assertEqual(cel.lado_camera("quero a frontal"), "user")
        self.assertEqual(cel.lado_camera(""), "environment")

    def test_ip_tailscale_so_identificacao(self):
        self.assertEqual(cel.validar_ip_tailscale("100.100.36.66"),
                         "100.100.36.66")
        self.assertEqual(cel.validar_ip_tailscale("192.168.0.10"), "")
        self.assertEqual(cel.validar_ip_tailscale("100.200.1.1"), "")
        r = cel.responder("abre a câmera do celular",
                          ip_tailscale="100.100.36.66")
        self.assertIn("100.100.36.66", r)
        self.assertIn("não publica", r)
        self.assertIn("local", r)

    def test_html_getusermedia_foto_e_parada(self):
        h = cel.html_ao_vivo("100.100.36.66", "frontal")
        self.assertIn("getUserMedia", h)
        self.assertIn('"user"', h)
        self.assertIn("playsinline", h)
        self.assertIn("toBlob", h)
        self.assertIn("getTracks", h)
        self.assertIn("pagehide", h)
        self.assertIn("isSecureContext", h)
        self.assertIn("NotAllowedError", h)
        self.assertNotIn("fetch(", h)
        self.assertNotIn("XMLHttpRequest", h)

    def test_app_sem_ruview_preserva_camera_ip(self):
        # RuView removido do app (PR #477, 16/12). As cameras continuam.
        with open(os.path.join(RAIZ, "app.py"), encoding="utf-8") as f:
            app = f.read()
        self.assertNotIn("RuView", app)
        self.assertNotIn("ruview", app)
        self.assertNotIn("zeus_ruview", app)
        self.assertIn("📱 Câmera do celular (item 32)", app)
        self.assertIn("📱 Câmera do celular", app)
        self.assertIn("zeus_camera_celular", app)
        self.assertIn("🎥 Câmera IP ao vivo (item 32)", app)
        self.assertIn("🎥 Câmera IP ao vivo", app)
        self.assertIn("zeus_camera_ip", app)
        self.assertLess(app.index("zeus_camera_celular as _cel32"),
                        app.index("zeus_camera_ip as _cam32"))

    def test_pwa_https_camera_nativa_e_iframe(self):
        with open(os.path.join(RAIZ, "zeus-app.html"), encoding="utf-8") as f:
            pwa = f.read()
        self.assertIn('allow="clipboard-read; clipboard-write; microphone; camera; autoplay"', pwa)
        self.assertIn("getUserMedia", pwa)
        self.assertIn("cel-trocar", pwa)
        self.assertIn("cel-tirar", pwa)
        self.assertIn("isSecureContext", pwa)
        self.assertNotIn("fetch(", pwa)


if __name__ == "__main__":
    unittest.main()

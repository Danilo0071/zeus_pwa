import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from agentes import zeus_camera_ip as cam


class TestCameraIP(unittest.TestCase):
    def test_gatilho_natural(self):
        self.assertTrue(cam.eh_camera("abre a câmera ao vivo"))
        self.assertTrue(cam.eh_camera("mostra a camera pelo tailscale"))
        self.assertFalse(cam.eh_camera("qual o saldo do trade?"))
        self.assertIsNone(cam.responder("bom dia"))

    def test_detecta_tipos(self):
        self.assertEqual(cam.detectar_tipo("http://100.101.2.3/snapshot.jpg"), "snapshot")
        self.assertEqual(cam.detectar_tipo("http://100.101.2.3/video/mjpeg"), "mjpeg")
        self.assertEqual(cam.detectar_tipo("https://pc.tail1234.ts.net/api/stream.m3u8?src=camera"), "hls")
        self.assertEqual(cam.detectar_tipo("rtsp://192.168.0.10:554/stream1"), "rtsp")
        self.assertEqual(cam.detectar_tipo("http://100.101.2.3/x", "hls"), "hls")

    def test_tailscale_e_mixed_content(self):
        d = cam.diagnostico("http://100.101.2.3:8080/mjpeg")
        self.assertTrue(d["tailscale"])
        self.assertTrue(d["mixed_content"])
        self.assertFalse(cam.eh_tailscale("http://192.168.0.10/mjpeg"))
        self.assertTrue(cam.eh_tailscale("https://pc.tail1234.ts.net/api/stream.m3u8"))

    def test_senha_nunca_ecoa(self):
        r = cam.responder("abre a câmera", url="https://pc.ts.net/api/stream.m3u8",
                          usuario="danilo", senha="segredo123")
        self.assertNotIn("segredo123", r)
        self.assertNotIn("danilo", cam.url_mascarada(
            cam.url_com_auth("https://pc.ts.net/x.m3u8", "danilo", "segredo123")))

    def test_html_snapshot_refresh_e_mjpeg(self):
        h = cam.html_ao_vivo("http://100.101.2.3/snapshot.jpg", refresh_s=1.0)
        self.assertIn("setInterval", h)
        self.assertIn("_ts=", h)
        h2 = cam.html_ao_vivo("https://pc.ts.net/api/stream.mjpeg")
        self.assertIn("MJPEG", h2)

    def test_html_hls_video(self):
        h = cam.html_ao_vivo("https://pc.tail1234.ts.net/api/stream.m3u8?src=camera")
        self.assertIn("<video", h)
        self.assertIn("playsinline", h)

    def test_rtsp_pede_ponte(self):
        r = cam.responder("ver a câmera", url="rtsp://192.168.0.10:554/stream1")
        self.assertIn("go2rtc", r)
        self.assertIn("tailscale serve", r)
        self.assertIn("ponte", cam.html_ao_vivo("rtsp://192.168.0.10:554/stream1"))

    def test_sem_url_explica_tailscale(self):
        r = cam.responder("abre a câmera ao vivo", url="")
        self.assertIn("CAMERA_IP_URL", r)
        self.assertIn("Tailscale", r)


if __name__ == "__main__":
    unittest.main()

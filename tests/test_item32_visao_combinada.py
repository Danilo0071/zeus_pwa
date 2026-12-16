import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from agentes import zeus_visao_combinada as vc

RAIZ = os.path.join(os.path.dirname(__file__), "..")


class TestVisaoCombinada(unittest.TestCase):
    def test_gatilho_junto_nao_confunde_separados(self):
        self.assertTrue(vc.eh_visao_combinada("junta a câmera do iPhone com o RuView"))
        self.assertTrue(vc.eh_visao_combinada("abre a câmera com ruview na mesma tela"))
        self.assertTrue(vc.eh_visao_combinada("quero a visão combinada"))
        self.assertFalse(vc.eh_visao_combinada("abre a câmera do celular"))
        self.assertFalse(vc.eh_visao_combinada("abre o ruview"))
        self.assertIsNone(vc.responder("qual o saldo do trade?"))

    def test_responder_sem_sensor_honesto(self):
        r = vc.responder("junta os dois, câmera e ruview", server_url="")
        self.assertIn("uma tela", r)
        self.assertIn("aguardando sensor", r)
        self.assertIn("não liga", r)
        self.assertIn("local", r)

    def test_responder_com_servidor(self):
        r = vc.responder("camera com ruview",
                         server_url="http://192.168.0.50:3000")
        self.assertIn("192.168.0.50:3000", r)
        self.assertIn("overlay", r)

    def test_html_sem_sensor_camera_e_aviso(self):
        h = vc.html_ao_vivo("", lado="frontal", ip_tailscale="100.100.36.66")
        self.assertIn("getUserMedia", h)
        self.assertIn('"user"', h)
        self.assertIn("vc-overlay", h)
        self.assertIn("vc-vitais", h)
        self.assertIn("RuView aguardando sensor", h)
        self.assertIn('var wsUrl="";', h)
        self.assertIn("100.100.36.66", h)
        self.assertNotIn("fetch(", h)

    def test_html_com_sensor_ws_overlay_vitais(self):
        h = vc.html_ao_vivo("http://192.168.0.50:3000", lado="traseira")
        self.assertIn("ws://192.168.0.50:3001/ws/sensing", h)
        self.assertIn('"environment"', h)
        self.assertIn("keypoints", h)
        self.assertIn("breathing_rate_bpm", h)
        self.assertIn("heartrate_bpm", h)
        self.assertIn("person_count", h)
        self.assertIn("vc-opacidade", h)
        self.assertIn("pagehide", h)

    def test_app_hook_antes_dos_separados_e_expander(self):
        with open(os.path.join(RAIZ, "app.py"), encoding="utf-8") as f:
            app = f.read()
        self.assertIn("📱📡 Câmera + RuView (item 32)", app)
        self.assertIn("zeus_visao_combinada", app)
        self.assertLess(app.index("zeus_visao_combinada as _vc32"),
                        app.index("zeus_camera_celular as _cel32"))
        self.assertLess(app.index("zeus_visao_combinada as _vc32"),
                        app.index("zeus_ruview as _rv32"))
        # separados preservados
        self.assertIn("📱 Câmera do celular (item 32)", app)
        self.assertIn("📡 RuView ao vivo (item 32)", app)
        self.assertIn("🎥 Câmera IP ao vivo (item 32)", app)


if __name__ == "__main__":
    unittest.main()

import os,sys,unittest
from datetime import datetime
from zoneinfo import ZoneInfo
sys.path.insert(0,os.path.join(os.path.dirname(__file__),".."))
from agentes import zeus_factual as zf
AGORA=datetime(2026,12,16,14,29,tzinfo=ZoneInfo("America/Sao_Paulo"))
class TestRelogio(unittest.TestCase):
    def test_que_horas_frase_real(self):
        r=zf.responder("Zeus, que horas são agora?",agora=AGORA)
        self.assertIn("14:29",r); self.assertIn("quarta-feira",r)
        self.assertIn("16 de dezembro de 2026",r)
    def test_data_e_dia_semana(self):
        self.assertIn("14:29",zf.responder("qual a data de hoje?",agora=AGORA))
        self.assertIn("quarta-feira",zf.responder("que dia da semana é hoje?",agora=AGORA))
    def test_guard_hora_errada_1432(self):
        r=zf.aplicar_guard("que horas são?","⏰ Agora são 14:32 (horário de Brasília).",agora=AGORA)
        self.assertIn("14:29",r); self.assertNotIn("14:32",r)
    def test_guard_hora_certa_intacta(self):
        ok="Agora são 14:29."
        self.assertEqual(zf.aplicar_guard("que horas são?",ok,agora=AGORA),ok)
    def test_conversa_sem_relogio(self):
        self.assertIsNone(zf.responder("oi Zeus, tudo bem?",agora=AGORA))
if __name__=="__main__": unittest.main()

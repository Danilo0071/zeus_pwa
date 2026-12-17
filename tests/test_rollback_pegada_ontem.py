import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "agentes"))
import zeus_plano_exec as z
PLANO={"par":"INJUSDT","lado":"BUY","zona_min":4.62,"zona_max":4.70,"stop_pct":2.0,"tp_pct":5.0,"margem_max_pct":20,"vol_min":0.85}
class T(unittest.TestCase):
 def test_manual_score_contra_zona_entra(self):
  ok,m,rr=z.avaliar_plano(PLANO,4.649,2.35,-0.0114,0.1,score=-4);self.assertTrue(ok,m);self.assertGreaterEqual(rr,1.8)
 def test_funding_ausente_fail_closed(self):
  ok,m,_=z.avaliar_plano(PLANO,4.649,2.35,None,0.1,score=-4);self.assertFalse(ok);self.assertIn("sem funding",m)
 def test_vol_min_sugerido_nao_fura_piso(self):
  planos=z.carregar_planos_exec([dict(PLANO,vol_min=0.5)]);self.assertEqual(planos,[])
 def test_anti_churn_mantido(self):
  ok,m,_=z.avaliar_plano(PLANO,4.649,2.35,-0.01,0.1,score=-4,stops_hoje=2);self.assertFalse(ok);self.assertIn("anti_churn",m)
 def test_auto_score_contra_barra(self):
  ok,m,_=z.avaliar_plano(dict(PLANO,origem="auto"),4.649,2.35,-0.01,0.1,score=-4);self.assertFalse(ok);self.assertIn("score",m)
if __name__=="__main__":unittest.main()

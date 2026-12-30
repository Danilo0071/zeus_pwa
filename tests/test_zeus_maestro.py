import os,sys,unittest
sys.path.insert(0,os.path.join(os.path.dirname(__file__),"..","agentes"))
from zeus_maestro import *
class T(unittest.TestCase):
 def test_roteador(self):
  self.assertEqual(classificar("oi"),1);self.assertEqual(classificar("busca página"),2)
  self.assertEqual(classificar("debug arquitetura"),3)
  r=Roteador();self.assertEqual(r.registrar_falha("t",1),1);self.assertEqual(r.registrar_falha("t",1),2);self.assertTrue(r.log)
 def test_token_cache(self):
  c=ContadorToken(100);self.assertTrue(c.registrar("a",85)["aviso_80"])
  c.cache_set("q","r");self.assertEqual(c.cache_get("q"),"r")
 def test_loop_prova_limite(self):
  self.assertTrue(loop_maestro("x",lambda i,p:{"provado":i==2,"prova":"teste ok"})["ok"])
  self.assertFalse(loop_maestro("x",lambda i,p:{"provado":False})["ok"])
 def test_maestro_paralelo(self):
  r=delegar({"hermes":"candles","demeter":"risco"},lambda k,v:k+":"+v)
  self.assertEqual(r["hermes"],"hermes:candles")
 def test_cartao_playwright_voz_memoria(self):
  self.assertFalse(cartao_acesso("github","ler")["senha_no_zeus"])
  self.assertIn("nunca ordem",plano_playwright("https://x")["regra"])
  self.assertTrue(list(voz_streaming(["oi"]))[0]["interrompivel"])
  m=MemoriaProcedimentos();m.guardar("login github",["cartão"]);self.assertTrue(m.buscar("github"))
if __name__=="__main__":unittest.main()

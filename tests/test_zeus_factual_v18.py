# v18: busca direta rapida geral + caminho aprendido sem LLM.
import json, os, sys, tempfile, time, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from agentes import zeus_factual as f

class V18(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        os.environ["ZEUS_FACTUAL_CACHE_PATH"] = os.path.join(self.tmp, "caminhos.json")
        f._CACHE_MEM.clear()
    def tearDown(self):
        f._CACHE_MEM.clear()
        os.environ.pop("ZEUS_FACTUAL_CACHE_PATH", None)
    def lento(self, seg=30):
        def pesquisar(consulta):
            time.sleep(seg); return {"ok": False}
        return pesquisar
    def test_chaveiro_patinga_osm_rapido_e_aprende(self):
        ini=time.time()
        r=f.responder("preciso de um chaveiro em patinga",
            pesquisar=self.lento(), formatar=lambda r:"",
            buscar_local=lambda termo,cidade:[{"nome":"Chaveiro Central","telefone":"(31) 3822-1234","endereco":"Centro","fonte":"https://www.openstreetmap.org/node/1"}],
            chat_id="v18a")
        self.assertLess(time.time()-ini, 3)
        self.assertIn("Chaveiro Central: (31) 3822-1234", r)
        self.assertNotIn("patinga", r.lower().replace("ipatinga",""))
        reg=f.caminho_aprendido("chaveiro em Ipatinga")
        self.assertEqual(reg["fontes"][0], "osm")
        with open(os.environ["ZEUS_FACTUAL_CACHE_PATH"]) as fh:
            self.assertTrue(json.load(fh))
        # 2a vez: cache aprendido, sem rede lenta
        ini=time.time()
        r2=f.responder("chaveiro mais perto", pesquisar=self.lento(),
                       formatar=lambda r:"", buscar_local=lambda *a: (_ for _ in ()).throw(AssertionError("rede")), chat_id="v18b")
        self.assertLess(time.time()-ini, 1)
        self.assertIn("3822-1234", r2)
    def test_guincho_web_telefone(self):
        r=f.responder("guincho mais perto em Ipatinga",
            pesquisar=lambda c:{"ok":True,"titulo":"Guincho Vale do Aço","trecho":"Atendimento 24h (31) 99999-0000","url":"https://exemplo.com/guincho"},
            formatar=lambda r:r["trecho"],
            buscar_local=lambda termo,cidade:[], chat_id="v18c")
        self.assertIn("99999-0000", r)
    def test_joalheria_preco_web(self):
        r=f.responder("melhores preços de joalheria em patinga",
            pesquisar=lambda c:{"ok":True,"titulo":"Joalheria Central","trecho":"Aliança ouro 18k R$ 1.899,00","url":"https://exemplo.com/loja"},
            formatar=lambda r:r["trecho"],
            buscar_local=lambda termo,cidade:[], chat_id="v18d")
        self.assertIn("R$ 1.899,00", r)
    def test_ouro_rapido(self):
        r=f.responder("Qual o valor do ouro em Ipatinga",
            pesquisar=self.lento(), formatar=lambda r:"",
            buscar_local=lambda *a:[], chat_id="v18e",
            buscar_ouro=lambda:{"XAUBRL":{"bid":"20925.00","ask":"20935.00","timestamp":str(int(time.time()))}})
        self.assertIn("/g (24k)", r); self.assertIn("18k", r)
    def test_noticia_local_rapida(self):
        r=f._responder_rapido_v18("manchetes de Ipatinga hoje",
            buscar_web=lambda c:[{"titulo":"Obra no Centro de Ipatinga MG começa hoje","trecho":"","url":"https://exemplo.com/n"}])
        self.assertIn("Obra no Centro", r)
    def test_prazo_padrao_menor_10(self):
        self.assertLessEqual(f._prazo_busca(), 9.5)
    def test_parse_web_rapida(self):
        pagina='<a class="result__a" href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fexemplo.com%2Fx">Chaveiro &amp; Cia</a><a class="result__snippet" href="#">Tel (31) 3822-9999</a>'
        out=f.buscar_web_rapida("chaveiro Ipatinga MG", get_texto=lambda u,t: pagina)
        self.assertEqual(out[0]["url"], "https://exemplo.com/x")
        self.assertIn("3822-9999", out[0]["trecho"])
if __name__=="__main__":
    unittest.main()

import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from agentes import zeus_factual as zf
FALHA={"ok":False,"erro":"x HTTP 432","motores":"tavily=n0"}
LOJAS=[{"nome":"Guincho Central","endereco":"Av. A, 10, Centro",
        "telefone":"+55 31 90000-0000",
        "fonte":"https://www.openstreetmap.org/node/7"}]
class V8(unittest.TestCase):
    def test_guincho_mais_perto(self):
        self.assertTrue(zf.eh_busca_local("um guincho mais perto"))
        self.assertEqual(zf.termo_local("procura nome de guincho mais perto"),"guincho")
        v=zf.variantes_busca_local("guincho mais perto")
        self.assertTrue(any("guincho Ipatinga MG telefone" in x for x in v))
        self.assertTrue(any("marketplace" in x for x in v))
        self.assertTrue(any("instagram" in x for x in v))
        r=zf.responder("um guincho mais perto",pesquisar=lambda c:FALHA,
            formatar=lambda r:"HTTP 432",buscar_local=lambda t,c:LOJAS)
        self.assertIn("Guincho Central",r);self.assertIn("90000-0000",r)
        self.assertIn("Quer link ou endereço?",r);self.assertNotIn("HTTP 432",r);self.assertNotIn("http",r)
    def test_chaveiro_ipatinga_osm_tag(self):
        self.assertEqual(zf.termo_local("preciso de um chaveiro em Patinga"),"chaveiro")
        def get(url,params=None,data=None):
            if "nominatim" in url:return[{"lat":"-19.46","lon":"-42.53"}]
            assert b"key_cutter" in data
            return{"elements":[{"type":"node","id":5,"tags":{"name":"Chaves Central","phone":"+55 31 91111-1111"}}]}
        lojas=zf.buscar_locais_osm("chaveiro",get=get)
        self.assertEqual(lojas[0]["telefone"],"+55 31 91111-1111")
    def test_encanador_e_termo_livre(self):
        self.assertEqual(zf.termo_local("encanador perto de mim"),"encanador")
        self.assertTrue(zf.eh_busca_local("preciso de um amolador de facas perto de mim"))
        # v9: amolador canoniza para afiador (dicionario)
        self.assertEqual(zf.termo_local("preciso de um amolador de facas perto de mim"),"afiador")
        def get(url,params=None,data=None):
            if "nominatim" in url:return[{"lat":"-19.46","lon":"-42.53"}]
            assert b"amolador" in data  # name~termo livre
            return{"elements":[]}
        self.assertEqual(zf.buscar_locais_osm("amolador de facas",get=get),[])
    def test_conversa_sem_busca(self):
        self.assertFalse(zf.eh_busca_local("tudo bem com você?"))
if __name__=="__main__":unittest.main()

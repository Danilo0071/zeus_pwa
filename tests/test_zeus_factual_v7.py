import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from agentes import zeus_factual as zf

FALHA = {"ok": False, "erro": "nenhum resultado tavily=HTTP 432",
         "motores": "tavily=n0 HTTP 432"}
LOJAS = [{"nome": "Loja Teste", "endereco": "Av. Central, 10, Centro",
          "fonte": "https://www.openstreetmap.org/node/9"}]

class V7(unittest.TestCase):
    def test_joalheria_variantes_marketplace_instagram(self):
        v = zf.variantes_busca_local(
            "melhores joalherias de Patinga preço ouro aliança")
        self.assertTrue(any("Ipatinga MG" in x for x in v))
        self.assertTrue(any("site:facebook.com/marketplace" in x for x in v))
        self.assertTrue(any("site:instagram.com" in x for x in v))
        self.assertNotIn("Patinga", " ".join(v).replace("Ipatinga", ""))

    def test_loja_tenis_fallback_osm_curto_sem_preco(self):
        vistas = []
        r = zf.responder("onde comprar tênis em Patinga? busca loja",
            pesquisar=lambda c: vistas.append(c) or FALHA,
            formatar=lambda r: "TECNICO HTTP 432",
            buscar_local=lambda termo, cidade: LOJAS)
        self.assertTrue(zf.eh_busca_local("onde comprar tênis em Ipatinga"))
        self.assertTrue(any("marketplace" in c for c in vistas))
        self.assertTrue(any("instagram" in c for c in vistas))
        self.assertIn("Loja Teste: sem preço conferido", r)
        self.assertNotIn("facebook.com", r)
        self.assertNotIn("instagram.com", r)
        self.assertIn("Quer link ou endereço?", r)
        self.assertIn("sem preço conferido", r)
        self.assertNotIn("R$", r); self.assertNotIn("HTTP 432", r)

    def test_mecanico_categoria_e_osm_tag(self):
        self.assertEqual(zf.termo_local("preciso de um mecânico em Ipatinga"),
                         "mecanico")
        def get(url, params=None, data=None):
            if "nominatim" in url:
                return [{"lat": "-19.4683", "lon": "-42.5367"}]
            assert b"car_repair" in data
            return {"elements": [{"type": "node", "id": 3, "tags": {
                "name": "Oficina Central", "addr:street": "Rua B"}}]}
        lojas = zf.buscar_locais_osm("mecanico", get=get)
        self.assertEqual(lojas[0]["nome"], "Oficina Central")

    def test_noticia_local_variantes(self):
        v = zf.variantes_busca_local("notícias de Patinga hoje")
        self.assertTrue(all("Ipatinga MG" in x for x in v))
        self.assertTrue(zf.eh_factual_atual("manchetes de Ipatinga hoje"))
        r = zf.responder("notícias de Ipatinga hoje",
            pesquisar=lambda c: {"ok": True},
            formatar=lambda r: "manchete com fonte http://x")
        self.assertIn("manchete com fonte", r)
        self.assertNotIn("http", r); self.assertIn("Quer o link?", r)

    def test_sucesso_web_local_curto_sem_links(self):
        r = zf.responder("loja de celular em Ipatinga preço",
            pesquisar=lambda c: {"ok": True},
            formatar=lambda r: ("Loja de celular em Ipatinga MG, "
                                "preço R$ 999,00. "
                                "Fonte: http://loja.exemplo/celular"))
        self.assertIn("Loja de celular", r)
        self.assertIn("R$ 999,00", r)
        self.assertNotIn("Marketplace", r); self.assertNotIn("Instagram", r)
        self.assertIn("Quer link ou endereço?", r)

    def test_conversa_normal_sem_busca_local(self):
        self.assertFalse(zf.eh_busca_local("tudo bem com você?"))
        self.assertIsNone(zf.responder("tudo bem com você?"))

if __name__ == "__main__":
    unittest.main()

import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from agentes import zeus_factual as zf

FRASE = ("Faço uma pra mim em Patinga qual o melhor preço de ouro "
         "nas joalherias")
FALHA = {"ok": False, "erro": "nenhum resultado: bing-rss=sem itens, "
         "tavily=HTTP 432", "motores": "tavily=n0 HTTP 432"}
LOJAS = [{"nome": "Joalheria Teste", "endereco": "Av. Central, 10, Centro",
          "fonte": "https://www.openstreetmap.org/node/1"}]

class V6(unittest.TestCase):
    def test_variantes_reescritas_ipatinga(self):
        v = zf.variantes_consulta(FRASE)
        self.assertEqual(v, ["joalherias Ipatinga MG aliança ouro preço",
                             "aliança ouro 18k Ipatinga MG",
                             "joalheria centro Ipatinga MG"])
        self.assertNotIn("Patinga", " ".join(v).replace("Ipatinga", ""))

    def test_caratinga_preservada(self):
        v = zf.variantes_consulta("joalherias em Caratinga aliança ouro")
        self.assertTrue(all("Caratinga MG" in x for x in v))

    def test_frase_real_fallback_osm_sem_preco_inventado(self):
        vistas = []
        r = zf.responder(FRASE,
            pesquisar=lambda c: vistas.append(c) or FALHA,
            formatar=lambda r: "DETALHE TECNICO HTTP 432",
            buscar_local=lambda cidade: LOJAS)
        self.assertLessEqual(len(vistas), 2)  # v18: 1 consulta rapida + OSM paralelo
        self.assertIn("Joalheria Teste: sem preço conferido", r)
        self.assertIn("Quer link ou endereço?", r)
        self.assertNotIn("http", r)
        self.assertIn("sem preço conferido", r)
        self.assertNotIn("HTTP", r); self.assertNotIn("motores", r)
        self.assertNotIn("R$", r)

    def test_variante_ok_para_na_primeira(self):
        vistas = []
        r = zf.responder(FRASE,
            pesquisar=lambda c: vistas.append(c) or {"ok": True},
            formatar=lambda r: ("Joalheria Teste em Ipatinga MG — loja "
                                "de aliança de ouro. "
                                "Fonte: https://exemplo.com/joalheria"),
            buscar_local=lambda c: LOJAS)
        self.assertTrue(r.startswith("Joalheria Teste"))
        # v13: pedido plural coleta ate 3 lojas (dedupe: mesma
        # loja nas variantes vira 1 item, oferta uma vez)
        self.assertLessEqual(len(vistas), 5)
        self.assertEqual(r.count("Joalheria Teste"), 1)
        self.assertEqual(r.count("Quer link ou endereço?"), 1)
        self.assertIn("sem preço conferido", r)

    def test_erro_usuario_limpo_2_linhas(self):
        r = zf.responder("qual a cotação do dólar hoje?",
            pesquisar=lambda c: FALHA,
            formatar=lambda r: "DETALHE TECNICO HTTP 432 motores")
        self.assertEqual(len(r.splitlines()), 1)
        self.assertNotIn("HTTP", r); self.assertNotIn("motores", r)

    def test_osm_parse_sem_chave(self):
        def get(url, params=None, data=None):
            if "nominatim" in url:
                return [{"lat": "-19.4683", "lon": "-42.5367"}]
            return {"elements": [{"type": "node", "id": 7, "tags": {
                "name": "Ouro Vale", "addr:street": "Rua A",
                "addr:housenumber": "5", "addr:suburb": "Centro"}}]}
        lojas = zf.buscar_joalherias_osm(get=get)
        self.assertEqual(lojas[0]["nome"], "Ouro Vale")
        self.assertIn("Rua A", lojas[0]["endereco"])
        self.assertIn("openstreetmap.org/node/7", lojas[0]["fonte"])

if __name__ == "__main__":
    unittest.main()

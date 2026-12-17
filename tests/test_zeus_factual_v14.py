import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from agentes import zeus_factual as zf

FALHA = {"ok": False, "erro": "x", "motores": "t"}
FB_LOGIN = {"ok": True, "titulo": "Entrar no Facebook",
            "url": "https://www.facebook.com/login/",
            "trecho": "Entre no Facebook para continuar."}
CRIME = {"ok": True,
         "titulo": "Assalto provoca prejuízo de R$ 200 mil em joias",
         "url": "https://exemplo.com/noticia",
         "trecho": "Criminoso invadiu joalheria em Ipatinga MG."}
TADJ = {"ok": True, "titulo": "Tadj Mahall Joalheria (@tadjmahall)",
        "url": "https://instagram.com/tadjmahall",
        "trecho": "Joalheria em Ipatinga MG, aliança de ouro, loja."}
COTACAO = {"ok": True, "titulo": "Cotação do ouro hoje",
           "url": "https://exemplo.com/ouro",
           "trecho": "Ouro a R$ 712,40 o grama hoje."}

def busca(consulta):
    c = zf._norm(consulta)
    if "cotacao ouro grama" in c:
        return dict(COTACAO)
    if "marketplace" in c or "facebook" in c:
        return dict(FB_LOGIN)  # login nunca e loja
    if "tadj" in c:
        return dict(CRIME)
    return dict(TADJ)


def _ouro_fake(url, timeout):
    # v20: ouro direto sempre primeiro; fake offline R$ 712,40/g
    import time as _t
    bid = 712.40 * zf._OURO_ONCA_G
    return {"XAUBRL": {"bid": str(bid), "ask": str(bid),
                       "timestamp": str(int(_t.time()))}}

class V14(unittest.TestCase):
    def setUp(self):
        zf._CONTEXTO_LOCAL.clear()
        zf._OURO_CACHE.clear()
        zf._OURO_GET_JSON = _ouro_fake

    def tearDown(self):
        zf._OURO_GET_JSON = None
        zf._OURO_CACHE.clear()

    def test_frase_exata_valor_ouro_ipatinga(self):
        t = "Qual o valor do ouro em Ipatinga"
        self.assertTrue(zf.eh_preco_ouro(t))
        self.assertTrue(zf.eh_intencao_compra_preco(t))
        self.assertIsNone(zf.extrair_servico_livre(t))
        r = zf.responder(t, pesquisar=busca,
                         formatar=lambda x: "página inteira",
                         chat_id=42, buscar_local=lambda a, b: [])
        self.assertIn("Ouro hoje: R$ 712,40/g", r)
        self.assertIn("Tadj Mahall Joalheria: sem preço conferido", r)
        self.assertEqual(r.count("Quer link ou endereço?"), 1, r)
        for lixo in ("Entrar no Facebook", "sem número conferido",
                     "Assalto", "prejuízo"):
            self.assertNotIn(lixo.lower(), r.lower())

    def test_sequencia_joalheria_valor_la_valor_ipatinga(self):
        r1 = zf.responder(
            "Busque os melhores preços nas joalherias em Ipatinga "
            "pois quero comprar uma aliança de ouro",
            pesquisar=busca, formatar=lambda x: "x", chat_id=123)
        self.assertIn("sem preço conferido", r1)
        self.assertNotIn("sem número", r1)
        r2 = zf.responder("Qual a valor do ouro lá",
                          pesquisar=busca, formatar=lambda x: "x",
                          chat_id=123)
        self.assertIn("Tadj Mahall Joalheria: sem preço conferido", r2)
        self.assertIn("Ouro hoje: R$ 712,40/g", r2)
        self.assertNotIn("sem número", r2)
        r3 = zf.responder("Qual o valor do ouro em Ipatinga",
                          pesquisar=busca, formatar=lambda x: "x",
                          chat_id=123)
        self.assertIn("Ouro hoje: R$ 712,40/g", r3)
        self.assertIn("sem preço conferido", r3)
        for r in (r1, r2, r3):
            self.assertEqual(r.count("Quer link ou endereço?"), 1, r)
            self.assertNotIn("facebook", r.lower())
            self.assertNotIn("assalto", r.lower())

    def test_valor_ouro_sem_cidade_sem_contexto(self):
        for t in ("qual o valor do ouro", "cotação do ouro",
                  "preço do ouro hoje", "quanto tá o ouro"):
            self.assertTrue(zf.eh_preco_ouro(t), t)
            r = zf.responder(t, pesquisar=busca,
                             formatar=lambda x: "x", chat_id=77)
            self.assertIn("R$ 712,40/g", r, (t, r))
            self.assertNotIn("sem número", r)

    def test_so_login_e_crime_nao_inventa(self):
        def so_lixo(consulta):
            c = zf._norm(consulta)
            if "cotacao" in c:
                return dict(FALHA)
            return dict(FB_LOGIN)
        zf._OURO_GET_JSON = lambda url, t: (_ for _ in ()).throw(OSError("fora"))
        r = zf.responder("Qual o valor do ouro em Ipatinga",
                         pesquisar=so_lixo, formatar=lambda x: "x",
                         chat_id=8, buscar_local=lambda a, b: [])
        self.assertIn("Não conferi", r)
        self.assertNotIn("Facebook", r)
        self.assertNotIn("sem número", r)

    def test_guard_template_telefone_refaz(self):
        r = zf.aplicar_guard(
            "Qual o valor do ouro em Ipatinga",
            "Entrar no Facebook: sem número conferido\n"
            "Quer link ou endereço?",
            pesquisar=busca, formatar=lambda x: "x", chat_id=42)
        self.assertIn("R$ 712,40/g", r)
        self.assertNotIn("Facebook", r)
        self.assertNotIn("sem número", r)

    def test_servico_continua_telefone(self):
        # Nao quebrar v8/v9: chaveiro segue template numero.
        self.assertEqual(zf.servico_local("chaveiro mais perto"),
                         "chaveiro")
        self.assertFalse(zf.eh_preco_ouro("chaveiro mais perto"))

if __name__ == "__main__":
    unittest.main()

import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from agentes import zeus_factual as zf

FALHA = {"ok": False, "erro": "x", "motores": "tavily=n0"}
CRIME = {"ok": True,
         "titulo": "Assalto à mão armada provoca prejuízo de "
                   "R$ 200 mil em joias no Centro de Ipatinga MG",
         "url": "https://exemplo.com/noticia-assalto",
         "trecho": "Criminoso invadiu joalheria e causou prejuízo."}
TADJ = {"ok": True, "titulo": "Tadj Mahall Joalheria (@tadjmahall)",
        "url": "https://instagram.com/tadjmahall",
        "trecho": "Fotos e vídeos do Instagram da joalheria "
                  "em Ipatinga MG, aliança de ouro."}
COTACAO = {"ok": True, "titulo": "Cotação do ouro hoje",
           "url": "https://exemplo.com/ouro",
           "trecho": "Ouro a R$ 712,40 o grama hoje."}

def busca(consulta):
    c = zf._norm(consulta)
    if "cotacao ouro grama" in c:
        return dict(COTACAO)
    if "tadj" in c:
        return dict(CRIME)  # crime tem que ser rejeitado
    return dict(TADJ)


def _ouro_fake(url, timeout):
    # v20: ouro direto sempre primeiro; fake offline R$ 712,40/g
    import time as _t
    bid = 712.40 * zf._OURO_ONCA_G
    return {"XAUBRL": {"bid": str(bid), "ask": str(bid),
                       "timestamp": str(int(_t.time()))}}

class V13(unittest.TestCase):
    def setUp(self):
        zf._CONTEXTO_LOCAL.clear()
        zf._OURO_CACHE.clear()
        zf._OURO_GET_JSON = _ouro_fake

    def tearDown(self):
        zf._OURO_GET_JSON = None
        zf._OURO_CACHE.clear()

    def test_sequencia_danilo_sem_crime_sem_duplicar(self):
        r1 = zf.responder(
            "Busque os melhores preços nas joalherias em Ipatinga "
            "pois quero comprar uma aliança de ouro",
            pesquisar=busca, formatar=lambda x: "página inteira",
            chat_id=123)
        self.assertIn("Tadj Mahall Joalheria", r1)
        self.assertIn("sem preço conferido", r1)
        self.assertEqual(r1.count("Quer link ou endereço?"), 1, r1)
        # guard do bot compactando de novo nao duplica oferta
        r1g = zf.aplicar_guard(
            "Busque os melhores preços nas joalherias em Ipatinga",
            r1, chat_id=123)
        self.assertEqual(r1g.count("Quer link ou endereço?"), 1, r1g)

        r2 = zf.responder("Qual a valor do ouro lá",
                          pesquisar=busca,
                          formatar=lambda x: "página inteira",
                          chat_id=123)
        self.assertIn("Tadj Mahall Joalheria: sem preço conferido", r2)
        self.assertIn("Ouro hoje: R$ 712,40/g", r2)
        self.assertIn("não é o preço da loja", r2)
        self.assertEqual(r2.count("Quer link ou endereço?"), 1, r2)
        for lixo in ("Assalto", "prejuízo", "200 mil", "criminoso"):
            self.assertNotIn(lixo.lower(), r2.lower())

    def test_followup_com_preco_da_loja(self):
        zf.responder("preço de joalheria em Ipatinga aliança ouro",
                     pesquisar=busca, formatar=lambda x: "x",
                     chat_id=7)
        com_preco = {"ok": True,
                     "titulo": "Tadj Mahall Joalheria Ipatinga MG",
                     "url": "https://exemplo.com/tadj",
                     "trecho": "Loja: aliança de ouro por "
                               "R$ 2.499,00 no centro."}
        r = zf.responder("e quanto custa nessa loja?",
                         pesquisar=lambda c: dict(com_preco),
                         formatar=lambda x: "x", chat_id=7)
        self.assertIn("R$ 2.499,00", r)
        self.assertEqual(r.count("Quer link ou endereço?"), 1, r)

    def test_followup_link_e_endereco_contexto(self):
        zf.responder("preço de joalheria em Ipatinga aliança ouro",
                     pesquisar=busca, formatar=lambda x: "x",
                     chat_id=9)
        r = zf.responder("manda o link", pesquisar=busca,
                         formatar=lambda x: "x", chat_id=9)
        self.assertIn("Tadj Mahall", r)
        self.assertNotIn("Assalto", r)

    def test_sem_contexto_valor_ouro_nao_inventa_loja(self):
        r = zf.responder("Qual a valor do ouro lá",
                         pesquisar=lambda c: dict(CRIME),
                         formatar=lambda x: "x", chat_id=999,
                         buscar_local=lambda t, c: [])
        if r:
            self.assertNotIn("Assalto", r)
            self.assertNotIn("Tadj", r)

    def test_contexto_isolado_por_chat(self):
        zf.responder("preço de joalheria em Ipatinga aliança ouro",
                     pesquisar=busca, formatar=lambda x: "x",
                     chat_id=1)
        self.assertIsNone(zf.eh_followup_contexto(
            "Qual a valor do ouro lá", chat_id=2))
        self.assertIsNotNone(zf.eh_followup_contexto(
            "Qual a valor do ouro lá", chat_id=1))

    def test_guard_crime_followup_refaz(self):
        zf.responder("preço de joalheria em Ipatinga aliança ouro",
                     pesquisar=busca, formatar=lambda x: "x",
                     chat_id=5)
        r = zf.aplicar_guard(
            "Qual a valor do ouro lá",
            "Assalto à mão armada provoca prejuízo de R$ 200 mil "
            "em joias no Centro de Ipatinga MG",
            pesquisar=busca, formatar=lambda x: "x", chat_id=5)
        self.assertNotIn("Assalto", r)
        self.assertIn("sem preço conferido", r)
        self.assertEqual(r.count("Quer link ou endereço?"), 1, r)

if __name__ == "__main__":
    unittest.main()

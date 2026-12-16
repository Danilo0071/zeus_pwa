import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from agentes import zeus_factual as zf
FALHA={"ok":False,"erro":"x HTTP 432","motores":"tavily=n0"}
LOJAS=[{"nome":"Tornearia Central","endereco":"Rua A, 1, Centro",
        "telefone":"+55 31 92222-2222",
        "fonte":"https://www.openstreetmap.org/node/11"}]
class V9(unittest.TestCase):
    def test_palavra_sozinha_ativa(self):
        for palavra,termo in [("guincho","guincho"),("chaveiro","chaveiro"),
                ("torneiro","torneiro"),("eletricista","eletricista"),
                ("hotel","hotel"),("babá","baba"),("ótica","otica"),
                ("guinchos","guincho"),("soldador","soldador"),
                ("funileiro","funileiro"),("azulejista","azulejista"),
                ("professor particular","professor particular"),
                ("posto de gasolina","posto de gasolina"),
                ("material de construção","material de construcao"),
                ("joalheria","joalheria")]:
            self.assertTrue(zf.eh_busca_local(palavra),palavra)
            self.assertTrue(zf.eh_factual_atual(palavra),palavra)
            self.assertEqual(zf.termo_local(palavra),termo,palavra)
            v=zf.variantes_busca_local(palavra)
            self.assertTrue(any("Ipatinga MG" in x for x in v),palavra)
    def test_frase_curta_torneiro_guincho_chaveiro_eletricista(self):
        for frase,termo in [("tem torneiro perto?","torneiro"),
                ("um guincho mais perto","guincho"),
                ("chaveiro em Patinga","chaveiro"),
                ("preciso de um eletricista","eletricista"),
                ("qual o telefone de um torneiro mecanico?","torneiro"),
                ("oficina mecanica perto de mim","mecanico")]:
            self.assertTrue(zf.eh_busca_local(frase),frase)
            self.assertEqual(zf.termo_local(frase),termo,frase)
            v=zf.variantes_busca_local(frase)
            self.assertTrue(any("%s Ipatinga MG"%termo in x for x in v),frase)
            self.assertTrue(any("marketplace" in x for x in v),frase)
            self.assertTrue(any("instagram" in x for x in v),frase)
        r=zf.responder("torneiro",pesquisar=lambda c:FALHA,
            formatar=lambda r:"HTTP 432",buscar_local=lambda t,c:LOJAS)
        self.assertIn("Tornearia Central",r);self.assertIn("92222-2222",r)
        self.assertIn("Quer link ou endereço?",r);self.assertNotIn("HTTP 432",r);self.assertNotIn("http",r)
    def test_dicionario_completo_presente(self):
        for termo in ("torneiro","soldador","funileiro","tapeceiro",
                "relojoeiro","afiador","calheiro","gesseiro","azulejista",
                "encanador","eletricista","chaveiro","guincho",
                "borracheiro","mecanico","pintor","pedreiro","marceneiro",
                "serralheiro","vidraceiro","dedetizacao","diarista",
                "cuidador","baba","professor particular",
                "tecnico de celular","tecnico de geladeira",
                "tecnico de ar condicionado","tecnico de lavadora",
                "instalador","montador de moveis","frete","motoboy",
                "delivery","farmacia","padaria","mercado","restaurante",
                "barbearia","salao de beleza","petshop","veterinario",
                "dentista","academia","escola","creche","hotel",
                "pousada","posto de gasolina","oficina","autopecas",
                "material de construcao","papelaria","otica","joalheria"):
            self.assertIn(termo,zf._SERVICOS,termo)
    def test_conversa_longa_e_financeiro_sem_busca(self):
        self.assertFalse(zf.eh_busca_local(
            "meu vizinho e eletricista e ontem ele consertou a casa toda"))
        self.assertFalse(zf.eh_busca_local("mercado financeiro hoje"))
        self.assertFalse(zf.eh_busca_local("tudo bem com você?"))
if __name__=="__main__":unittest.main()

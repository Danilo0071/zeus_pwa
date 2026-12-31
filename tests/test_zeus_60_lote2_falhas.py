"""Lote2/reteste 30/12: 19 chuva virou conta 0,49; 38 colchao
repetiu Wi-Fi da 36; oferta/noticia de mercado emendada em
conceitual (9,31,37)."""
import os, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "agentes"))
import agentes.zeus_app_servidor as zs

class TestLote2Falhas(unittest.TestCase):
    def _resp(self, p):
        r = zs.resposta_com_prazo(p, owner="teste2", conversa_id="t2-"+p[:16])
        self.assertTrue(r.get("final"), r)
        return r["resposta"]
    def test_19_exata_nao_e_conta(self):
        r = self._resp("Se a previsão diz 70% de chance de chuva, significa que vai chover 70% do dia?")
        n = zs._sem_acento(r)
        self.assertIn("probabilidade", n); self.assertIn("nao e 70% do dia", n)
        self.assertNotIn("0,49", r)
    def test_19_parafrases(self):
        for p in ("70% de probabilidade de chover quer dizer que chove 70% do dia?",
                  "Previsão com 40% de chance de chuva significa chuva em 40% do tempo?",
                  "Se der 80% de chance de chover, vai chover o dia todo?"):
            r = zs._resposta_conceitual_direta(p)
            self.assertIsNotNone(r, p)
            self.assertIn("probabilidade", zs._sem_acento(r["resposta"]))
    def test_19_todos_caminhos_antes_calculadora(self):
        p = "Se a previsão diz 70% de chance de chuva, significa que vai chover 70% do dia?"
        for fn in (zs._deterministico_v108, zs.conversar):
            r = fn(p)
            self.assertIn("probabilidade", zs._sem_acento(r["resposta"]), fn)
            self.assertNotIn("0,49", r["resposta"])
    def test_38_colchao_inflacao(self):
        r = self._resp("Guardar dinheiro embaixo do colchão protege da inflação?")
        n = zs._sem_acento(r)
        self.assertIn("nao protege", n); self.assertIn("poder de compra", n)
        self.assertNotIn("wi-fi", n); self.assertNotIn("ghz", n)
    def test_38_parafrase(self):
        r = zs._resposta_conceitual_direta("Dinheiro embaixo do colchão perde pra inflação?")
        self.assertIsNotNone(r)
        self.assertIn("poder de compra", zs._sem_acento(r["resposta"]))
    def test_dedupe_texto_diferente_nao_reaproveita(self):
        pid1 = zs._pedido_novo(owner="d", conversa_id="mesmo", texto="Por que Wi-Fi 2,4 GHz sofre interferência?")
        zs._pedido_concluir(pid1, {"resposta": "wifi", "final": True})
        self.assertIsNone(zs._pedido_existente("d", "mesmo", "Guardar dinheiro embaixo do colchão protege da inflação?"))
        pid2 = zs._pedido_novo(owner="d", conversa_id="mesmo", texto="Guardar dinheiro embaixo do colchão protege da inflação?")
        self.assertNotEqual(pid1, pid2)
        # retry do mesmo texto reusa
        self.assertEqual(pid2, zs._pedido_novo(owner="d", conversa_id="mesmo", texto="Guardar dinheiro embaixo do colchão protege da inflação?"))
    def test_estilo_conceitual_sem_oferta_mercado(self):
        fato = ("A inflacao corroi o poder de compra ao longo do tempo e "
                "o mercado de juros reage a isso com taxas maiores para "
                "quem guarda dinheiro parado sem rendimento algum.")
        for pergunta in ("Se meu salário sobe 5% e a inflação é 8%, ganhei ou perdi poder de compra?",
                         "Por que estrela pisca e planeta quase não pisca?",
                         "Quais são os principais gases do efeito estufa causados pelo ser humano?"):
            r = zs._estilo_zeus(fato, pergunta)
            n = zs._sem_acento(r)
            self.assertNotIn("quer que eu fique de olho", n)
            self.assertNotIn("na minha leitura", n)
            self.assertNotIn("viu o que rolou", n)

if __name__ == "__main__":
    unittest.main()

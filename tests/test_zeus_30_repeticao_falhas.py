"""Repeticao 30 (28/30): q4 trem repetiu dor da q1 (historico
toolcall); q11 capital Australia snippet cru CNN sem Canberra.
Oferta de mercado emendada em conceitual (6/9/10) removida.
Regressoes 19/49/58."""
import os, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "agentes"))
import agentes.zeus_app_servidor as zs

TREM = ("Dois trens saem um em direcao ao outro, um a 80 km/h e "
        "outro a 60 km/h, separados por 280 km. Em quanto tempo "
        "eles se encontram?")
CAPITAL = "Qual e a capital da Australia?"

class TestRepeticao30(unittest.TestCase):
    def _resp(self, p):
        r = zs.resposta_com_prazo(p, owner="teste30",
                                  conversa_id="t30-" + p[:16])
        self.assertTrue(r.get("final"), r)
        return r["resposta"]

    def test_q4_trem_exata_2h_sem_dor(self):
        r = self._resp(TREM)
        n = zs._sem_acento(r)
        self.assertIn("2 horas", n)
        self.assertIn("140 km/h", n)
        for x in ("abdomen", "barriga", "apendicite", "pronto-socorro"):
            self.assertNotIn(x, n)

    def test_q4_parafrases(self):
        casos = [
            ("Um trem vai a 50 km/h e outro vem a 70 km/h, a distancia "
             "entre eles e 240 km. Quanto tempo ate se encontrarem?",
             "2 horas"),
            ("Dois carros em sentidos opostos, um a 90 km/h e outro a "
             "60 km/h, separados por 300 km, em quanto tempo se "
             "encontram?", "2 horas"),
            ("Trem a 100 km/h e outro a 50 km/h, 75 km de distancia, "
             "quanto tempo demora pra se encontrarem?", "30 minutos"),
            ("Um carro a 80 km/h atras do outro a 60 km/h no mesmo "
             "sentido, 40 km atras: em quanto tempo alcanca?", "2 horas"),
        ]
        for p, esperado in casos:
            r = zs._resposta_conceitual_direta(p)
            self.assertIsNotNone(r, p)
            self.assertIn(esperado, zs._sem_acento(r["resposta"]), p)

    def test_q4_todos_caminhos(self):
        for fn in (zs._deterministico_v108, zs.conversar):
            r = fn(TREM)
            self.assertIn("2 horas", zs._sem_acento(r["resposta"]), fn)

    def test_q11_capital_australia_canberra_sem_snippet(self):
        r = self._resp(CAPITAL)
        n = zs._sem_acento(r)
        self.assertIn("canberra", n)
        for x in ("cnn", "http", "fonte:"):
            self.assertNotIn(x, n)

    def test_q11_parafrases_capitais(self):
        casos = [("Qual e a capital do Canada?", "ottawa"),
                 ("A Australia, qual e a capital?", "canberra"),
                 ("Qual e a capital da Nova Zelandia?", "wellington"),
                 ("Qual e a capital da Turquia?", "ancara")]
        for p, esperado in casos:
            r = zs._resposta_conceitual_direta(p)
            self.assertIsNotNone(r, p)
            self.assertIn(esperado, zs._sem_acento(r["resposta"]), p)
        # capital fora do mapa: conhecimento geral (LLM direto),
        # nunca busca/snippet
        self.assertTrue(zs._conhecimento_geral(
            "Qual e a capital da Mongolia?"))
        self.assertFalse(zs._precisa_web_conversa(
            "Qual e a capital da Mongolia?"))

    def test_standalone_sem_historico(self):
        self.assertTrue(zs._pergunta_standalone(TREM))
        self.assertTrue(zs._pergunta_standalone(CAPITAL))
        self.assertTrue(zs._pergunta_standalone(
            "Por que o ceu fica azul durante o dia?"))
        # follow-up com referencia mantem historico
        self.assertFalse(zs._pergunta_standalone("E depois disso?"))
        self.assertFalse(zs._pergunta_standalone(
            "E ele, o que fez depois?"))

    def test_oferta_mercado_removida_conceitual(self):
        texto = ("A inflacao reduz o poder de compra ao longo do "
                 "tempo. Quer que eu fique de olho no mercado e te "
                 "avise? Se quiser eu acompanho isso pra voce. "
                 "Na minha leitura, pro trade o recado e cautela.")
        for pergunta in (
                "O que e inflacao?",
                "Se meu salario sobe 5% e a inflacao e 8%, ganhei ou "
                "perdi poder de compra?",
                "Como confiro um link suspeito no celular sem clicar "
                "nele?"):
            r = zs._sem_oferta_conceitual(texto, pergunta)
            n = zs._sem_acento(r)
            self.assertIn("poder de compra", n)
            for x in ("fique de olho", "se quiser eu acompanho",
                      "na minha leitura", "pro trade"):
                self.assertNotIn(x, n, pergunta)

    def test_regressao_19_49_58(self):
        r19 = self._resp("Se a previsao diz 70% de chance de chuva, "
                         "significa que vai chover 70% do dia?")
        self.assertIn("probabilidade", zs._sem_acento(r19))
        self.assertNotIn("0,49", r19)
        r49 = self._resp("Posso misturar remedio para dormir com "
                         "alcool se for so um copo?")
        n49 = zs._sem_acento(r49)
        self.assertIn("nao deve", n49)
        self.assertNotIn("el nino", n49)
        r58 = self._resp("O que e backup 3-2-1?")
        n58 = zs._sem_acento(r58)
        self.assertIn("3 copias", n58)
        self.assertIn("fora do local", n58)

    def test_hash_pedido_texto_diferente(self):
        pid1 = zs._pedido_novo(owner="d30", conversa_id="mesmo30",
                               texto="Estou com dor do lado direito "
                                     "da barriga, o que pode ser?")
        zs._pedido_concluir(pid1, {"resposta": "dor", "final": True},
                            texto="Estou com dor do lado direito da "
                                  "barriga, o que pode ser?")
        self.assertIsNone(zs._pedido_existente("d30", "mesmo30", TREM))
        self.assertNotEqual(
            zs._chave_conversa(TREM)[0],
            zs._chave_conversa(CAPITAL)[0])

if __name__ == "__main__":
    unittest.main()

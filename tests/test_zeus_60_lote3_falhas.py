"""Lote3/reteste 30/12 noite: 19 chuva AINDA virava conta 0,49 na
pagina direta (calculadora do CLIENTE zeus-app-fix.js rodava antes
do servidor; teste unitario do servidor passava, caminho vivo nao),
58 backup 3-2-1 virava conta 0, 49 remedio+alcool repetiu El Nino
da 47 no LLM, oferta de mercado emendada em 38/43."""
import json, os, subprocess, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "agentes"))
import agentes.zeus_app_servidor as zs

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

class TestClienteCalculadora(unittest.TestCase):
    """Caminho vivo equivalente: extrai calcular/ehContaExplicita do
    zeus-app-fix.js e roda em Node, como a pagina direta roda."""
    def _calc(self, frases):
        js = open(os.path.join(RAIZ, "zeus-app-fix.js")).read()
        ini = js.index("var NUM_EXT=")
        fim = js.index("window.__zeusFixCalcular=calcular;")
        trecho = js[ini:fim]
        script = (
            "function semAcento(t){return String(t||'').toLowerCase()"
            ".normalize('NFD').replace(/[\\u0300-\\u036f]/g,'');}\n"
            "var window={};\n" + trecho +
            "\nvar frases=" + json.dumps(frases) + ";"
            "\nconsole.log(JSON.stringify(frases.map(function(f){"
            "return calcular(f);})))")
        out = subprocess.run(["node", "-e", script], capture_output=True,
                             text=True, timeout=30)
        self.assertEqual(out.returncode, 0, out.stderr)
        return json.loads(out.stdout.strip().splitlines()[-1])

    def test_conceitual_com_numero_nunca_e_conta(self):
        frases = [
            "Se a previsão diz 70% de chance de chuva, significa que vai chover 70% do dia?",
            "70% de probabilidade de chover quer dizer que chove 70% do dia?",
            "Previsão com 40% de chance de chuva significa chuva em 40% do tempo?",
            "O que é backup 3-2-1?",
            "Como funciona a regra 3-2-1 de backup?",
            "Posso misturar remédio para dormir com álcool se for só um copo?",
            "Guardar dinheiro embaixo do colchão protege da inflação?",
            "Se meu salário sobe 5% e a inflação é 8%, ganhei ou perdi poder de compra?",
            "Por que pagar só o mínimo do cartão vira uma bola de neve?",
        ]
        self.assertEqual(self._calc(frases), [None] * len(frases))

    def test_conta_explicita_continua_conta(self):
        casos = {
            "quanto é 15% de 200": 30,
            "15% de 200": 30,
            "calcula 70% de 70": 49,
            "quanto é 17% de 843": 143.31,
            "3-2-1": 0,
            "um mais um": 2,
            "quinze por cento de duzentos": 30,
            "raiz quadrada de 2025": 45,
            "qual é a raiz quadrada de 2025?": 45,
        }
        frases = list(casos)
        self.assertEqual(self._calc(frases), [casos[f] for f in frases])

class TestServidorConceitual(unittest.TestCase):
    def _resp(self, p):
        r = zs.resposta_com_prazo(p, owner="teste3", conversa_id="t3-" + p[:16])
        self.assertTrue(r.get("final"), r)
        return r["resposta"]

    def test_19_49_58_exatas(self):
        r = self._resp("Se a previsão diz 70% de chance de chuva, significa que vai chover 70% do dia?")
        self.assertIn("probabilidade", zs._sem_acento(r)); self.assertNotIn("0,49", r)
        r = self._resp("Posso misturar remédio para dormir com álcool se for só um copo?")
        n = zs._sem_acento(r)
        self.assertIn("nao deve", n); self.assertIn("sedacao", n)
        self.assertNotIn("el nino", n); self.assertNotIn("pacifico", n)
        r = self._resp("O que é backup 3-2-1?")
        n = zs._sem_acento(r)
        self.assertIn("3 copias", n); self.assertIn("2 midias", n)
        self.assertIn("fora do local", n); self.assertNotEqual(r.strip(), "Dá 0")

    def test_49_58_parafrases(self):
        for p in ("Tomar calmante e beber uma cerveja pode?",
                  "Misturar zolpidem com vinho é perigoso?",
                  "Remédio pra dormir com um copo de whisky, pode?"):
            r = zs._resposta_conceitual_direta(p)
            self.assertIsNotNone(r, p)
            self.assertIn("sedacao", zs._sem_acento(r["resposta"]), p)
        for p in ("Como funciona a regra 3-2-1 de backup?",
                  "Backup tres dois um, o que significa?"):
            r = zs._resposta_conceitual_direta(p)
            self.assertIsNotNone(r, p)
            self.assertIn("3 copias", zs._sem_acento(r["resposta"]), p)

    def test_38_43_sem_oferta_mercado(self):
        for p in ("Guardar dinheiro embaixo do colchão protege da inflação?",
                  "Por que pagar só o mínimo do cartão vira uma bola de neve?"):
            r = self._resp(p); n = zs._sem_acento(r)
            self.assertNotIn("fique de olho", n, p)
            self.assertNotIn("na minha leitura", n, p)
        fato = ("Guardar dinheiro parado perde poder de compra com a "
                "inflacao. Na minha leitura, isso mexe com juros e "
                "com o nosso trade junto. Quer que eu fique de olho "
                "nisso pra voce?")
        for p in ("Guardar dinheiro embaixo do colchão protege da inflação?",
                  "Por que pagar só o mínimo do cartão vira uma bola de neve?"):
            n = zs._sem_acento(zs._sem_oferta_conceitual(fato, p))
            self.assertNotIn("fique de olho", n); self.assertNotIn("trade", n)
            self.assertIn("poder de compra", n)
        # noticia de verdade mantem o gancho
        self.assertIn("fique de olho", zs._sem_acento(
            zs._sem_oferta_conceitual(fato, "quais as noticias do mercado hoje?")))

    def test_pedido_hash_texto_descarta_outro(self):
        pid = zs._pedido_novo(owner="d3", conversa_id="turno49",
                              texto="Posso misturar remédio para dormir com álcool?")
        # resultado de outro texto (El Nino) nao conclui nem entrega
        self.assertFalse(zs._pedido_concluir(
            pid, {"resposta": "El Nino e aquecimento do Pacifico"},
            texto="O que é El Niño?"))
        estado, resultado = zs._pedido_do_dono(pid, "d3", "turno49")
        self.assertNotEqual(estado, "completed"); self.assertIsNone(resultado)
        pid2 = zs._pedido_novo(owner="d3", conversa_id="turno49b",
                               texto="Posso misturar remédio para dormir com álcool?")
        self.assertTrue(zs._pedido_concluir(
            pid2, {"resposta": "Nao deve"},
            texto="Posso misturar remédio para dormir com álcool?"))
        estado, resultado = zs._pedido_do_dono(pid2, "d3", "turno49b")
        self.assertEqual(estado, "completed")
        self.assertEqual(resultado["pedido"], pid2)
        self.assertEqual(resultado["turno"], "turno49b")
        self.assertEqual(resultado["texto_hash"],
                         zs._chave_conversa(
                             "Posso misturar remédio para dormir com álcool?")[0])

    def test_cliente_confere_texto_hash(self):
        js = open(os.path.join(RAIZ, "zeus-app-fix.js")).read()
        self.assertIn("d.texto_hash!==textoHash", js)
        self.assertIn("ehContaExplicita", js)

if __name__ == "__main__":
    unittest.main()

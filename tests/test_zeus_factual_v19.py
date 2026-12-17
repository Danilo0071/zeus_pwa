# v19: regressao geral 16/12 18:31 -- dolar/clima/ouro/chaveiro
# pensando e resposta vazia/nao conferi (chat+Telegram).
import json, os, sys, tempfile, time, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from agentes import zeus_factual as f

class V19(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        os.environ["ZEUS_FACTUAL_CACHE_PATH"] = os.path.join(self.tmp, "caminhos.json")
        f._CACHE_MEM.clear(); f._MOEDA_CACHE.clear()
    def tearDown(self):
        f._CACHE_MEM.clear(); f._MOEDA_CACHE.clear()
        os.environ.pop("ZEUS_FACTUAL_CACHE_PATH", None)
    def lento(self, seg=30):
        def pesquisar(consulta):
            time.sleep(seg); return {"ok": False}
        return pesquisar
    def test_gate_clima_e_moeda_fala_normal(self):
        for frase in ("clima de patinho", "clima em Ipatinga",
                      "como ta o tempo hoje", "temperatura agora",
                      "dolar", "valor do dolar", "cotacao do euro",
                      "selic", "bitcoin hoje"):
            self.assertTrue(f.eh_factual_atual(frase), frase)
        self.assertIsNone(f.responder("me conta uma piada"))
    def test_dolar_direto_com_valor(self):
        linha = f._cotacao_moeda_direta(
            "qual o valor do dolar hoje",
            get_json=lambda u, t: {"USDBRL": {"bid": "5.7663",
                "ask": "5.7680", "timestamp": str(int(time.time()))}})
        self.assertEqual(linha, "Dólar hoje: R$ 5,77.")
    def test_selic_direta_bcb(self):
        linha = f._cotacao_moeda_direta(
            "taxa selic hoje",
            get_json=lambda u, t: [{"data": "16/12/2026", "valor": "13.75"}])
        self.assertEqual(linha, "Selic hoje: 13,75% ao ano.")
    def test_parse_ddg_lite(self):
        pagina = ("<a rel=\"nofollow\" href=\"//duckduckgo.com/l/?uddg="
                  "https%3A%2F%2Fexemplo.com%2Fx\" class='result-link'>"
                  "Chaveiro Opcao</a></td></tr><tr><td class='result-snippet'>"
                  "Telefone (31) 98617-7073 Ipatinga MG</td></tr>")
        out = f._parse_ddg(pagina)
        self.assertEqual(out[0]["url"], "https://exemplo.com/x")
        self.assertIn("98617-7073", out[0]["trecho"])
    def test_chaveiro_telefone_priorizado(self):
        r = f._resposta_web_rapida("chaveiro em Ipatinga", [
            {"titulo": "Lista de chaveiros", "trecho": "sem telefone aqui",
             "url": "https://exemplo.com/lista"},
            {"titulo": "Chaveiro Opcao", "trecho": "Telefone (31) 98617-7073",
             "url": "https://exemplo.com/opcao"}])
        self.assertIn("98617-7073", r)
        self.assertNotIn("sem número", r)
    def test_rapida_falha_nao_entra_fila_sequencial(self):
        # pesquisar lento injetado como fonte web + OSM vazio:
        # resposta honesta dentro do prazo, sem 2a chamada lenta.
        ini = time.time()
        r = f.responder("preciso de um chaveiro em Ipatinga",
                        pesquisar=self.lento(30), formatar=lambda r: "",
                        buscar_local=lambda termo, cidade: [],
                        chat_id="v19a")
        self.assertLess(time.time() - ini, 10)
        self.assertIn("chaveiro", r.lower())
if __name__ == "__main__":
    unittest.main()

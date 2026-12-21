# v17: valor do ouro traz o valor rapido (print 16/12 18:21:
# timeout de 30s sempre, nunca a resposta). Cotacao direta
# XAU-BRL + lojas OSM em paralelo, prazo total <10s; o
# pesquisar generico lento nao e chamado no caminho do ouro.
import os
import shutil
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "agentes"))

from agentes import zeus_factual as fat

FRASE = "Qual o valor do ouro em Ipatinga"


def _xau(grama=672.78):
    onca = grama * fat._OURO_ONCA_G
    return {"XAUBRL": {"code": "XAU", "codein": "BRL",
                       "bid": "%.2f" % onca, "ask": "%.2f" % onca,
                       "timestamp": str(int(time.time()))}}


class TestOuroRapido(unittest.TestCase):
    def setUp(self):
        fat._CONTEXTO_LOCAL.clear()
        fat._RETRY_FACTUAL.clear()
        with fat._OURO_CACHE_TRAVA:
            fat._OURO_CACHE.clear()
        # Cache de caminhos isolado por teste: sem isso o aprendizado de
        # um teste vazava para o outro e mudava a resposta do prazo.
        self._tmp = tempfile.mkdtemp(prefix="zeus-v17-")
        self._env_antes = os.environ.get("ZEUS_FACTUAL_CACHE_PATH")
        os.environ["ZEUS_FACTUAL_CACHE_PATH"] = os.path.join(
            self._tmp, "caminhos.json")
        fat._CACHE_MEM.clear()

    def tearDown(self):
        if self._env_antes is None:
            os.environ.pop("ZEUS_FACTUAL_CACHE_PATH", None)
        else:
            os.environ["ZEUS_FACTUAL_CACHE_PATH"] = self._env_antes
        fat._CACHE_MEM.clear()
        shutil.rmtree(self._tmp, ignore_errors=True)

    def test_frase_exata_valor_rapido_sem_pesquisar_lento(self):
        chamadas = []

        def lento(consulta):
            chamadas.append(consulta)
            time.sleep(30)
            return {"ok": False}

        inicio = time.time()
        resp = fat.responder(
            FRASE, pesquisar=lento, formatar=lambda r: "",
            buscar_local=lambda *a: [{"nome": "Joalheria Teste"}],
            buscar_ouro=lambda: _xau(), chat_id="v17-exata")
        self.assertLess(time.time() - inicio, 3.0)
        self.assertEqual(chamadas, [])  # generico fora do caminho
        self.assertIn("Ouro hoje: R$ 672,78/g (24k)", resp)
        self.assertIn("18k R$ 504,59/g", resp)
        self.assertIn("Joalheria Teste: sem preço conferido", resp)
        self.assertNotIn("Não conferi", resp)
        self.assertEqual(resp.count("Quer link ou endereço?"), 1)

    def test_producao_sem_pesquisar_usa_direta(self):
        resp = fat.responder(
            FRASE, buscar_local=lambda *a: [],
            buscar_ouro=lambda: _xau(700.0), chat_id="v17-prod")
        self.assertIn("Ouro hoje: R$ 700,00/g", resp)

    def test_lojas_lentas_nao_seguram_o_valor(self):
        def lojas_lentas(*a):
            time.sleep(30)
            return [{"nome": "Loja Lenta"}]

        inicio = time.time()
        resp = fat.responder(
            FRASE, buscar_local=lojas_lentas,
            buscar_ouro=lambda: _xau(), chat_id="v17-lojas")
        # Valor sai com a graca curta das lojas, bem abaixo
        # dos 30s do timeout antigo e do teto de 10s da v17.
        self.assertLess(time.time() - inicio, 5.0)
        self.assertIn("R$ 672,78/g", resp)
        self.assertNotIn("Loja Lenta", resp)

    def test_direta_lenta_respeita_prazo_total(self):
        import threading
        original = fat._prazo_ouro
        # v87: prazo curto real (0,1 s) e tarefa presa num sinal em vez
        # de sleep(30). O teste mede o prazo total, nao o sleep.
        fat._prazo_ouro = lambda: 0.1
        solta = threading.Event()
        terminou = threading.Event()

        def direta_lenta():
            solta.wait(10)
            terminou.set()
            return _xau()

        try:
            inicio = time.monotonic()
            resp = fat.responder(
                FRASE, buscar_local=lambda *a: [],
                buscar_ouro=direta_lenta, chat_id="v17-prazo")
            self.assertLess(time.monotonic() - inicio, 1.0)
            self.assertIn("Não conferi o valor do ouro agora", resp)
            self.assertIn("tente de novo", resp)
            self.assertFalse(terminou.is_set())
        finally:
            fat._prazo_ouro = original
            solta.set()

    def test_cache_e_parse_sanidade(self):
        chamadas = []

        def get_json(url, timeout):
            chamadas.append((url, timeout))
            self.assertLessEqual(timeout, 4.0)
            return _xau()

        c1 = fat._buscar_cotacao_ouro_direta(get_json=get_json)
        n1 = len(chamadas)  # v20: fontes paralelas
        c2 = fat._buscar_cotacao_ouro_direta(get_json=get_json)
        self.assertAlmostEqual(c1["brl_grama"], 672.78, places=2)
        self.assertEqual(c2["brl_grama"], c1["brl_grama"])
        self.assertEqual(len(chamadas), n1)  # 2a veio do cache
        self.assertTrue(any("XAU-BRL" in u for u, _ in chamadas))
        # Numero absurdo / cotacao velha nao vira resposta.
        self.assertIsNone(fat._parse_cotacao_ouro(
            {"XAUBRL": {"bid": "10", "ask": "11",
                        "timestamp": str(int(time.time()))}}))
        self.assertIsNone(fat._parse_cotacao_ouro(
            {"XAUBRL": {"bid": "21000", "ask": "21010",
                        "timestamp": str(int(time.time())
                                         - 30 * 86400)}}))

    def test_fonte_cai_usa_cache_stale_com_valor(self):
        fat._buscar_cotacao_ouro_direta(
            get_json=lambda url, timeout: _xau())
        with fat._OURO_CACHE_TRAVA:
            fat._OURO_CACHE["buscado_em"] = time.time() - 3600

        def cai(url, timeout):
            raise OSError("rede fora")

        cot = fat._buscar_cotacao_ouro_direta(get_json=cai)
        self.assertTrue(cot["stale"])
        self.assertIn("Última cotação conferida",
                      fat._linha_cotacao_ouro(cot))
        self.assertIn("R$ 672,78/g", fat._linha_cotacao_ouro(cot))

    def test_osm_ipatinga_sem_nominatim_timeout_curto(self):
        urls = []

        def get(url, params=None, data=None, timeout=12):
            urls.append((url, timeout))
            return {"elements": [
                {"type": "node", "id": 1,
                 "tags": {"name": "Joalheria OSM",
                          "addr:city": "Ipatinga"}}]}

        lojas = fat.buscar_joalherias_osm(
            "Ipatinga MG", get=get, timeout=4.0)
        self.assertEqual([x["nome"] for x in lojas],
                         ["Joalheria OSM"])
        # Contrato v21: com coordenada conhecida (Ipatinga) NAO chama
        # Nominatim; chama os 3 espelhos Overpass em paralelo. O teste
        # antigo esperava 1 URL, de antes dos espelhos (v21).
        self.assertFalse(any("nominatim" in u for u, _ in urls), urls)
        self.assertEqual(len(urls), len(fat._OVERPASS_URLS), urls)
        self.assertTrue(all("overpass" in u for u, _ in urls), urls)
        self.assertTrue(all(t == 4.0 for _, t in urls), urls)


if __name__ == "__main__":
    unittest.main()

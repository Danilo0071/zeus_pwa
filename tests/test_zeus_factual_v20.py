import os, sys, tempfile, time, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from agentes import zeus_factual as zf
from agentes import zeus_seguranca as seg
from types import SimpleNamespace

def _xau(grama=680.0):
    bid = grama * zf._OURO_ONCA_G
    return {"XAUBRL": {"bid": str(bid), "ask": str(bid),
                       "timestamp": str(int(time.time()))}}

class V20Ouro(unittest.TestCase):
    def setUp(self):
        os.environ["ZEUS_FACTUAL_CACHE_PATH"] = os.path.join(
            tempfile.mkdtemp(), "caminhos.json")
        zf._OURO_CACHE.clear(); zf._CONTEXTO_LOCAL.clear()
        zf._CACHE_MEM.clear()
    def tearDown(self):
        os.environ.pop("ZEUS_FACTUAL_CACHE_PATH", None)
        zf._OURO_GET_JSON = None; zf._OURO_CACHE.clear()
        zf._CACHE_MEM.clear()

    def test_ouro_com_pesquisar_producao_traz_valor(self):
        # caso vivo 18:48: pesquisar generico injetado nao desvia
        chamou = []
        def pesquisar_lento(c):
            chamou.append(c); time.sleep(5)
            return {"ok": False}
        zf._OURO_GET_JSON = lambda url, t: _xau()
        ini = time.time()
        r = zf.responder("Qual o valor do ouro em Ipatinga",
                         pesquisar=pesquisar_lento,
                         formatar=lambda x: "x", chat_id="v20a",
                         buscar_local=lambda a, b: [])
        self.assertLess(time.time() - ini, 4)
        self.assertIn("Ouro hoje: R$ 680,00/g", r)
        self.assertNotIn("Não conferi", r)

    def test_primeira_fonte_bloqueada_segunda_vence(self):
        def get_json(url, t):
            if "XAU-BRL" in url:
                raise OSError("bloqueado bot-hosting")
            if "XAU-USD" in url:
                return {"XAUUSD": {"bid": "3659.37",
                                   "timestamp": str(int(time.time()))},
                        "USDBRL": {"bid": "5.76"}}
            raise OSError("fora")
        cot = zf._buscar_cotacao_ouro_direta(get_json=get_json)
        self.assertIsNotNone(cot)
        self.assertAlmostEqual(cot["brl_grama"], 3659.37*5.76/zf._OURO_ONCA_G, places=2)

    def test_goldapi_terceira_fonte(self):
        def get_json(url, t):
            if "gold-api" in url:
                return {"price": 3659.37}
            if url.endswith("USD-BRL"):
                return {"USDBRL": {"bid": "5.76"}}
            raise OSError("fora")
        cot = zf._buscar_cotacao_ouro_direta(get_json=get_json)
        self.assertIn("gold-api", cot["fonte"])

    def test_cache_sem_valor_nunca_aprende_nem_serve(self):
        zf._aprender_caminho("Qual o valor do ouro em Ipatinga",
                             ["ouro_direto"], "x",
                             "Não conferi o valor do ouro agora.")
        self.assertIsNone(zf.caminho_aprendido(
            "Qual o valor do ouro em Ipatinga"))
        zf._cache_salvar(zf._chave_caminho(
            "Qual o valor do ouro em Ipatinga"),
            {"intencao": "ouro", "resposta": "sem preço conferido",
             "quando": time.time(), "ttl": 600})
        self.assertIsNone(zf._resposta_cache(
            "Qual o valor do ouro em Ipatinga"))
        self.assertIsNone(zf._cache_ouro_caminho_stale(
            "Qual o valor do ouro em Ipatinga"))

    def test_stale_com_valor_quando_fontes_caem(self):
        zf._OURO_GET_JSON = lambda url, t: _xau(675.0)
        r1 = zf.responder("Qual o valor do ouro em Ipatinga",
                          pesquisar=lambda c: {"ok": False},
                          formatar=lambda x: "x", chat_id="v20b",
                          buscar_local=lambda a, b: [])
        self.assertIn("R$ 675,00/g", r1)
        zf._OURO_CACHE.clear()
        def fora(url, t):
            raise OSError("todas fora")
        zf._OURO_GET_JSON = fora
        r2 = zf.responder("Qual o valor do ouro em Ipatinga",
                          pesquisar=lambda c: {"ok": False},
                          formatar=lambda x: "x", chat_id="v20b",
                          buscar_local=lambda a, b: [])
        self.assertIn("Última cotação conferida do ouro: R$ 675,00/g", r2)

class V20Seguranca(unittest.TestCase):
    def setUp(self):
        seg._PENDENTE.clear()

    def test_frase_danilo_ip_roteador(self):
        r1 = seg.responder(
            "Zeus, escaneia minha rede e me diz quais aparelhos "
            "estão conectados", env={}, chat_id=1)
        self.assertIn("Tailscale", r1)
        r2 = seg.responder("192.168.3.1", env={}, chat_id=1)
        self.assertIn("rede de casa", r2)
        self.assertIn("Tailscale", r2)
        self.assertNotIn("aparelhos conectados:", r2)

    def test_ip_privado_direto_nao_executa(self):
        chamou = []
        r = seg.responder("escaneia meu servidor 192.168.0.10",
                          runner=lambda c, t: chamou.append(c),
                          env={}, chat_id=2)
        self.assertIn("rede de casa", r)
        self.assertFalse(chamou)

    def test_ip_publico_autorizado_roda_nmap(self):
        cmds = []
        def runner(cmd, timeout):
            cmds.append(cmd)
            return SimpleNamespace(returncode=0,
                                   stdout="22/tcp open ssh", stderr="")
        r1 = seg.responder("escaneia minha rede", env={}, chat_id=3)
        r2 = seg.responder("8.8.8.8", runner=runner, env={}, chat_id=3)
        self.assertIn("22/tcp", r2)
        self.assertEqual(cmds[0][0], "nmap")
        self.assertEqual(cmds[0][-1], "8.8.8.8")

    def test_ip_publico_sem_autorizacao_nao_roda(self):
        chamou = []
        seg.responder("escaneia a rede", env={}, chat_id=4)
        r = seg.responder("8.8.4.4",
                          runner=lambda c, t: chamou.append(c),
                          env={}, chat_id=4)
        self.assertIn("autorizado", r)
        self.assertFalse(chamou)

    def test_contexto_isolado_por_chat(self):
        seg.responder("escaneia minha rede", env={}, chat_id=5)
        self.assertIsNone(seg.responder("192.168.3.1", env={}, chat_id=6))

if __name__ == "__main__":
    unittest.main()

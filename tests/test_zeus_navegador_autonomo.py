import sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from agentes.zeus_navegador_agente import interpretar_pedido, executar_plano, detectar_parada

def test_entra_site_busca():
    p = interpretar_pedido("Zeus entra no GitHub e busca zeus_pwa")
    assert p["url_inicial"] == "https://github.com"
    assert p["passos"][1] == {"acao": "buscar_no_site", "consulta": "zeus_pwa"}

def test_busca_geral_e_url():
    assert "duckduckgo" in interpretar_pedido("busca preço da gasolina")["url_inicial"]
    assert interpretar_pedido("abre https://example.com e confere")["url_inicial"] == "https://example.com"
    assert interpretar_pedido("oi, tudo bem?") is None

def test_login_para_com_cartao():
    assert detectar_parada("https://github.com/login", "Sign in", "Password")["tipo"] == "login"
    assert detectar_parada("https://x.com/checkout", "", "finalizar compra")["tipo"] == "pagamento"

class Campo:
    def count(self): return 1
    def is_visible(self): return True
    def fill(self, v): self.v = v
    def press(self, k): pass
class Loc:
    @property
    def first(self): return Campo()
class Pagina:
    url = "https://github.com/search?q=zeus"; _t = "Search"
    def goto(self, url, **k): self.url = url
    def wait_for_timeout(self, ms): pass
    def title(self): return self._t
    def locator(self, sel): return Loc()
    def evaluate(self, js):
        return "resultado zeus_pwa" if "document.body" in js else [["zeus_pwa", "https://github.com/x"]]

def test_executa_e_extrai():
    r = executar_plano(Pagina(), interpretar_pedido("entra no GitHub e busca zeus_pwa"))
    assert r["status"] == "concluido" and r["links"][0]["titulo"] == "zeus_pwa"
    assert any("buscou no site" in p for p in r["passos_feitos"])

def test_executa_para_login():
    pg = Pagina(); pg.url = "https://github.com/login"
    pg.evaluate = lambda js: "Sign in Password" if "document.body" in js else []
    r = executar_plano(pg, interpretar_pedido("entra no GitHub"), novnc_url="http://tela")
    assert r["status"] == "aguardando_autorizacao" and r["cartao"]["tela"] == "http://tela"

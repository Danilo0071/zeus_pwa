"""Mock puro: sem rede, sem cofre, sem bot. Roda da raiz do fix:
python3 -m unittest discover -s tests -v"""
import os, sys, types, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "agentes"))
# stubs das dependências pesadas da autonomia (não são o alvo)
for nome, attrs in {
    "agentes.zeus_testes_estaticos": {"testar_estatico": lambda a: {"ok": True, "erros": []}, "validar_caminhos": lambda a: []},
    "agentes.zeus_agente_equipe": {"acao_proibida": lambda t: False},
}.items():
    m = types.ModuleType(nome)
    for k, v in attrs.items(): setattr(m, k, v)
    sys.modules[nome] = m
_pkg = types.ModuleType("agentes")
_pkg.__path__ = [os.path.join(os.path.dirname(__file__), "..", "agentes")]
sys.modules["agentes"] = _pkg
from agentes.zeus_github_cliente import ClienteGitHub, CercaViolada, prova_valida
import zeus_github_autonomia as aut

PROVA = "ok=True fonte=r2 id=LC-20261215-093900-ABCD"

class ClienteFake:
    configurado = True
    def __init__(self): self.merges = []; self.comentarios = []
    def merge_pr(self, numero, prova=None):
        assert prova_valida(prova), prova
        self.merges.append((numero, prova)); return {"sha": "abc123"}
    def comentar_equipe(self, corpo): self.comentarios.append(corpo); return {"id": 1}
    def fechar_pr(self, numero): return {}

def autonomia(cliente, registrar=None, b2=True):
    st = {"propostas": {"GH-X": {"id": "GH-X", "titulo": "carimbos",
          "estado": "aguardando_confirmar", "pr": 286, "pr_url": "u",
          "arquivos": {}, "testes": {"ok": True}}}, "auditoria": []}
    kw = dict(cliente=cliente, modo="completo", registrar_licao=registrar)
    if b2: kw.update(b2_baixar=lambda c: None, b2_salvar=lambda c, o: True,
                     b2_listar=lambda p: [])
    return aut.AutonomiaGitHub(st, **kw), st

class TestGateCliente(unittest.TestCase):
    def test_prova_valida(self):
        self.assertTrue(prova_valida(PROVA))
        for ruim in (None, "", "ok=True", "ok=True fonte=local id=LC-20261215-093900-ABCD",
                     "ok=False fonte=r2 id=LC-20261215-093900-ABCD"):
            self.assertFalse(prova_valida(ruim), ruim)
    def test_merge_sem_prova_zero_chamadas(self):
        chamadas = []
        c = ClienteGitHub(token="x", transporte=lambda *a: chamadas.append(a) or (200, {}))
        with self.assertRaises(CercaViolada): c.merge_pr(286)
        with self.assertRaises(CercaViolada): c.merge_pr(286, prova="ok=True")
        self.assertEqual(chamadas, [])
    def test_merge_com_prova(self):
        def transp(metodo, url, headers, corpo):
            if metodo == "GET":
                return 200, {"head": {"ref": "zeus/proposta-gh-x"},
                             "base": {"ref": "main"}, "state": "open", "draft": False}
            return 200, {"sha": "abc123", "merged": True}
        c = ClienteGitHub(token="x", transporte=transp)
        self.assertTrue(c.merge_pr(286, prova=PROVA)["merged"])

class TestAutonomia(unittest.TestCase):
    def test_sem_b2_bloqueia_merge(self):
        cli = ClienteFake(); a, st = autonomia(cli, b2=False)
        r = a.decidir("CONFIRMAR")
        self.assertFalse(r["ok"]); self.assertIn("sem prova", r["erro"])
        self.assertEqual(cli.merges, [])
        self.assertEqual(st["propostas"]["GH-X"]["estado"], "aguardando_confirmar")
    def test_registra_e_mergeia_com_prova(self):
        cli = ClienteFake()
        reg = lambda *a, **k: {"ok": True, "id": "LC-20261215-093900-ABCD",
                               "fonte": "r2", "neuralese": "L=(e→c→r→" + PROVA + ")"}
        a, st = autonomia(cli, registrar=reg)
        r = a.decidir("CONFIRMAR")
        self.assertTrue(r["ok"], r); self.assertIn(PROVA, r["mensagem"])
        self.assertEqual(cli.merges, [(286, PROVA)])
        self.assertIn(PROVA, cli.comentarios[0])
        self.assertEqual(st["propostas"]["GH-X"]["prova_licao"], PROVA)
    def test_prova_invalida_do_handler_bloqueia(self):
        cli = ClienteFake()
        reg = lambda *a, **k: {"ok": True, "id": "inventado", "fonte": "local"}
        a, st = autonomia(cli, registrar=reg)
        r = a.decidir("CONFIRMAR")
        self.assertFalse(r["ok"]); self.assertEqual(cli.merges, [])

if __name__ == "__main__":
    unittest.main()

import os, sys, traceback, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "agentes"))
import zeus_autoconserto as ac

FONTE_BUG = '''"""Fixture isolada fora do trade (prova controlada)."""

def media(valores):
    return sum(valores) / len(valores)

def resumo(valores):
    return {"n": len(valores), "media": media(valores)}
'''
FONTE_OK = FONTE_BUG.replace(
    "    return sum(valores) / len(valores)",
    "    return sum(valores) / len(valores) if valores else 0.0")
TESTE = '''import unittest
from zeus_fixture_media import media, resumo
class T(unittest.TestCase):
    def test_media_vazia_nao_quebra(self):
        self.assertEqual(media([]), 0.0)
    def test_media_normal(self):
        self.assertEqual(media([2, 4]), 3.0)
        self.assertEqual(resumo([2, 4]), {"n": 2, "media": 3.0})
'''
CAMINHO = "agentes/zeus_fixture_media.py"


def _traceback_real():
    ns = {}
    exec(compile(FONTE_BUG, CAMINHO, "exec"), ns)
    try:
        ns["media"]([])
    except ZeroDivisionError:
        return traceback.format_exc()
    raise AssertionError("fixture devia quebrar")


class ClienteFake:
    configurado = True
    def __init__(self): self.branch = None; self.arquivos = {}
    def ler_arquivo_texto(self, caminho): return FONTE_BUG
    def listar_prs_abertos(self): return []
    def criar_branch_proposta(self, branch): self.branch = branch
    def gravar_arquivo(self, branch, caminho, conteudo, msg):
        self.arquivos[caminho] = conteudo
    def abrir_pr_rascunho(self, branch, titulo, corpo):
        return {"number": 999, "html_url": "https://exemplo/pr/999"}
    def arquivos_do_pr(self, n):
        return [{"filename": c, "additions": 1, "deletions": 1}
                for c in self.arquivos]


class TestAutoconserto(unittest.TestCase):
    def test_ponta_a_ponta_ate_gate_sem_merge(self):
        from zeus_github_autonomia import AutonomiaGitHub
        cli = ClienteFake()
        aut = AutonomiaGitHub({}, cliente=cli, modo="rascunho")
        r = ac.autoconsertar(_traceback_real(), {CAMINHO: FONTE_BUG},
                             llm=lambda prompt: FONTE_OK,
                             fonte_teste=TESTE, autonomia=aut)
        self.assertTrue(r["ok"], r)
        self.assertEqual(r["diagnostico"]["tipo"], "ZeroDivisionError")
        self.assertEqual(r["diagnostico"]["arquivo"], CAMINHO)
        self.assertFalse(r["teste_antes"]["ok"])
        self.assertTrue(r["teste_depois"]["ok"])
        self.assertIn("if valores else 0.0", r["diff"])
        self.assertTrue(r["proposta"]["ok"], r["proposta"])
        self.assertTrue(cli.branch.startswith("zeus/proposta-"))
        # Gate: modo rascunho bloqueia merge mesmo com CONFIRMAR.
        d = aut.decidir("CONFIRMAR")
        self.assertFalse(d["ok"])
        self.assertIn("rascunho", d["erro"])

    def test_patch_que_nao_corrige_nao_propoe(self):
        r = ac.autoconsertar(_traceback_real(), {CAMINHO: FONTE_BUG},
                             llm=lambda prompt: FONTE_BUG + "\n# nada\n",
                             fonte_teste=TESTE)
        self.assertFalse(r["ok"])
        self.assertEqual(r["etapa"], "teste_depois")
        self.assertIsNone(r["proposta"])

    def test_caminho_trade_recusado(self):
        tb = _traceback_real().replace(CAMINHO, "agentes/zeus_plano_exec.py")
        r = ac.autoconsertar(tb, {"agentes/zeus_plano_exec.py": FONTE_BUG},
                             llm=lambda prompt: FONTE_OK, fonte_teste=TESTE)
        self.assertFalse(r["ok"])
        self.assertEqual(r["etapa"], "validacao")


if __name__ == "__main__":
    unittest.main()

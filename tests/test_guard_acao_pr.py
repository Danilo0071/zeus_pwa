"""Guard: comentario de merge/fechar nao vira PR; diff vazio nao abre PR.

Causa 15/12: "mergear #355, nao criar PR novo" virou PR #358 vazio
(_TAREFA_CODIGO casava "criar" sem negacao; propor sem guard diff).
"""
from agentes import zeus_agente_equipe as eq
from agentes import zeus_github_autonomia as aut


class FakeAut:
    def __init__(self):
        self.chamadas = []

    def aprovar_pr(self, n, autor=None):
        self.chamadas.append(("merge", n, autor))
        return {"ok": True, "mensagem": "mergeada. Licao ok=True fonte=r2 id=LC-1"}

    def fechar_pr(self, n, autor=None):
        self.chamadas.append(("fechar", n, autor))
        return {"ok": True, "mensagem": "fechado"}

    def propor(self, *a):
        self.chamadas.append(("propor",))
        return {"ok": True, "pr": 999}


def _agente(fake):
    def llm_proibida(p):
        raise AssertionError("LLM chamada em acao de PR")
    return eq.AgenteEquipe({}, lambda *a: {"id": 1}, llm_proibida,
                           autonomia=fake)


def test_merge_nao_cria_pr_novo():
    f = FakeAut()
    r = _agente(f)._processar(
        "**Muse:** Zeus, mergear #355 aprovado, nao criar PR novo",
        "Muse", 1)
    assert (r, f.chamadas) == ("acao_pr", [("merge", 355, "Muse")])


def test_fechar_pr_rota_fechar():
    f = FakeAut()
    r = _agente(f)._processar(
        "**Muse:** Zeus, fechar PR #358 sem merge", "Muse", 2)
    assert (r, f.chamadas) == ("acao_pr", [("fechar", 358, "Muse")])


def test_nao_claude_recusado():
    f = FakeAut()
    r = _agente(f)._processar(
        "**Manos:** Zeus, mergear #355 aprovado", "Manos", 3)
    assert r == "acao_pr_recusada" and not f.chamadas


class FakeCliente:
    configurado = True

    def __init__(self):
        self.gravados = []
        self.branches = 0
        self.prs = 0

    def ler_arquivo_texto(self, c):
        return "x = 1\n" if c == "agentes/a.py" else None

    def listar_prs_abertos(self):
        return []

    def criar_branch_proposta(self, b):
        self.branches += 1

    def gravar_arquivo(self, b, c, conteudo, m):
        self.gravados.append(c)

    def abrir_pr_rascunho(self, b, t, corpo):
        self.prs += 1
        return {"number": 1, "html_url": "u"}

    def arquivos_do_pr(self, n):
        return [{"filename": c, "additions": 1, "deletions": 0}
                for c in self.gravados]


def test_propor_vazio_ou_identico_diff_vazio():
    for arqs in ({}, {"agentes/a.py": "x = 1\n"}):
        c = FakeCliente()
        a = aut.AutonomiaGitHub({}, cliente=c, modo="completo")
        r = a.propor("Merge #355 aprovado", "missao", arqs)
        assert not r["ok"] and r["erro_codigo"] == "diff_vazio"
        assert c.branches == c.prs == 0


def test_contexto_identico_sai_da_proposta():
    c = FakeCliente()
    a = aut.AutonomiaGitHub({}, cliente=c, modo="completo")
    r = a.propor("Corrige a", "altera agentes/a.py e cria tests/t.py",
                 {"agentes/a.py": "x = 1\n", "tests/t.py": "y = 2\n"})
    assert r["ok"] and c.gravados == ["tests/t.py"]

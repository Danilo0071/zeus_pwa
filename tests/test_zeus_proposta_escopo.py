"""Muse 15/12 (7748609773 / 7748722075): titulo do PR sem [Zeus]
duplicado e proposta que mexe em arquivo existente fora do pedido
bloqueia ANTES de criar branch (citado e contexto, nao alvo).
"""
import sys

sys.path.insert(0, "agentes")
import zeus_github_autonomia as aut
import zeus_github_cliente as cli

ALVO = "".join("alvo_%d = %d\n" % (i, i) for i in range(30))


class ClienteFake(cli.ClienteGitHub):
    def __init__(self, arquivos=None):
        self._token = "x"
        self._arquivos = arquivos or {}
        self.branch_criada = []
        self.titulos_pr = []

    def ler_arquivo_texto(self, caminho, ref="main"):
        return self._arquivos.get(caminho)

    def listar_prs_abertos(self):
        return []

    def criar_branch_proposta(self, branch):
        self.branch_criada.append(branch)
        return branch

    def gravar_arquivo(self, branch, caminho, conteudo, msg):
        return {"content": {"path": caminho}}

    def abrir_pr_rascunho(self, branch, titulo, corpo):
        self.titulos_pr.append(titulo)
        return {"number": 1, "html_url": "https://exemplo/1"}

    def arquivos_do_pr(self, numero):
        return [{"filename": "x", "additions": 1, "deletions": 0}]


def _aut(arquivos=None):
    c = ClienteFake(arquivos)
    return aut.AutonomiaGitHub({}, cliente=c, modo="completo"), c


def test_titulo_com_zeus_nao_duplica_prefixo():
    a, c = _aut()
    r = a.propor("[Zeus] Cerca encolhimento limites", "missao em "
                 "tests/test_novo.py", {"tests/test_novo.py": "x = 1\n"})
    assert r["ok"] is True
    assert c.titulos_pr == ["[Zeus] Cerca encolhimento limites"]


def test_titulo_vazio_vira_padrao():
    a, c = _aut()
    r = a.propor("[zeus]   ", "missao em tests/test_novo.py",
                 {"tests/test_novo.py": "x = 1\n"})
    assert r["ok"] is True
    assert c.titulos_pr == ["[Zeus] tarefa da equipe"]


def test_extra_existente_fora_do_pedido_bloqueia_antes_da_branch():
    a, c = _aut({"agentes/alvo.py": ALVO})
    r = a.propor("Cerca limites", "Cria tests/test_novo.py; "
                 "agentes/alvo.py e so contexto",
                 {"tests/test_novo.py": "x = 1\n",
                  "agentes/alvo.py": ALVO + "# mudou\n"})
    assert r["ok"] is False
    assert r["erro_codigo"] == "arquivo_fora_do_pedido"
    assert "agentes/alvo.py" in r["erro"]
    assert c.branch_criada == []


def test_extra_novo_permitido():
    a, c = _aut()
    r = a.propor("Cerca limites", "missao em tests/test_novo.py",
                 {"tests/test_novo.py": "x = 1\n",
                  "docs/nota.md": "# nota\n"})
    assert r["ok"] is True
    assert len(c.branch_criada) == 1


def test_arquivo_pedido_e_alterado_passa():
    a, c = _aut({"agentes/alvo.py": ALVO})
    r = a.propor("Ajuste", "missao: muda agentes/alvo.py e cria "
                 "tests/test_novo.py",
                 {"agentes/alvo.py": ALVO + "# ok\n",
                  "tests/test_novo.py": "x = 1\n"})
    assert r["ok"] is True
    assert len(c.branch_criada) == 1


def test_ordem_sem_caminho_nao_restringe():
    a, c = _aut({"agentes/alvo.py": ALVO})
    r = a.propor("Ajuste", "missao sem caminho escrito",
                 {"agentes/alvo.py": ALVO + "# ok\n"})
    assert r["ok"] is True
    assert len(c.branch_criada) == 1


def test_verbo_depois_do_caminho_conta_como_alvo():
    # CI 15/12: "em agentes/alvo.py muda uma linha" era lido como
    # contexto (verbo apenas depois do caminho) e a ordem legitima
    # morria com arquivo_fora_do_pedido.
    a, c = _aut({"agentes/alvo.py": ALVO})
    r = a.propor("Ajuste", "Zeus, em agentes/alvo.py muda uma "
                 "linha, integro.", {"agentes/alvo.py": ALVO + "# ok\n"})
    assert r["ok"] is True
    assert len(c.branch_criada) == 1


def test_contexto_sem_verbo_depois_segue_bloqueado():
    a, c = _aut({"agentes/alvo.py": ALVO})
    r = a.propor("Ajuste", "Cria tests/test_novo.py; agentes/alvo.py "
                 "fica so de leitura.", {"tests/test_novo.py": "x = 1\n",
                                        "agentes/alvo.py": ALVO + "# x\n"})
    assert r["ok"] is False
    assert r["erro_codigo"] == "arquivo_fora_do_pedido"
    assert c.branch_criada == []

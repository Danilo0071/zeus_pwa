"""Item 13: simulação offline, não é prova de execução no GitHub."""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Lock
from agentes.zeus_github_autonomia import AutonomiaGitHub
from agentes.zeus_github_cliente import ClienteGitHub, GitHubErro


class ServidorSimulado(ClienteGitHub):
    def __init__(self):
        super().__init__(token='teste')
        self.refs = set()
        self.prs = []
        self.lock = Lock()
        self.falha_ref = False
        self.barreira_listagem = None
        self.listagens_concorrentes = []

    def ler_arquivo_texto(self, caminho, ref='main'):
        return None

    def _chamar(self, metodo, caminho, payload=None):
        if metodo == 'GET' and caminho == '/pulls?state=open&base=main&per_page=100&page=1':
            with self.lock:
                resultado = [dict(p, number=i + 1, html_url='https://example.com/pr',
                                  head={'ref': p['head']})
                             for i, p in enumerate(self.prs)]
                if self.barreira_listagem is not None:
                    self.listagens_concorrentes.append(resultado)
            if self.barreira_listagem is not None:
                self.barreira_listagem.wait(timeout=5)
            return resultado
        if metodo == 'GET' and caminho == '/git/ref/heads/main':
            return {'object': {'sha': 'base'}}
        if metodo == 'POST' and caminho == '/git/refs':
            with self.lock:
                if self.falha_ref or payload['ref'] in self.refs:
                    raise GitHubErro('ref indisponivel ou existente')
                self.refs.add(payload['ref'])
            return {}
        if metodo == 'GET' and caminho.startswith('/contents/'):
            raise GitHubErro('GitHub GET -> 404')
        if metodo == 'PUT' and caminho.startswith('/contents/'):
            return {}
        if metodo == 'POST' and caminho == '/pulls':
            with self.lock:
                self.prs.append(payload)
                return {'number': len(self.prs), 'html_url': 'https://example.com/pr'}
        if metodo == 'GET' and '/files?' in caminho:
            return [{'filename': 'tests/test_foo.py', 'status': 'added', 'additions': 1, 'deletions': 0}]
        raise AssertionError((metodo, caminho))


def propor(c, titulo='Ajustar arquivo', missao='mesma missao'):
    a = AutonomiaGitHub({}, cliente=c, modo='completo')
    return a.propor(titulo, missao, {'tests/test_foo.py': 'x = 1\n'})


def test_primeiro_abre_segundo_barrado_entre_instancias():
    c = ServidorSimulado()
    assert propor(c)['ok'] is True
    assert propor(c, '  AJUSTAR   arquivo  ', 'MESMA  missao')['ok'] is False
    assert len(c.prs) == 1


def test_concorrentes_so_um_abre():
    c = ServidorSimulado()
    c.barreira_listagem = Barrier(2)
    with ThreadPoolExecutor(max_workers=2) as executor:
        resultados = list(executor.map(lambda _: propor(c), range(2)))
    assert c.listagens_concorrentes == [[], []]
    assert sum(r['ok'] for r in resultados) == 1
    assert len(c.refs) == 1
    assert len(c.prs) == 1


def test_missao_distinta_permitida():
    c = ServidorSimulado()
    assert propor(c)['ok'] and propor(c, titulo='Mudanca distinta', missao='outra missao')['ok']
    assert len(c.prs) == 2


def test_falha_da_ref_nao_abre_pr():
    c = ServidorSimulado()
    c.falha_ref = True
    assert not propor(c)['ok']
    assert c.prs == []


def test_mesma_missao_titulo_variado_barrado():
    c = ServidorSimulado()
    assert propor(c)['ok']
    segunda = propor(c, titulo='Titulo completamente diferente')
    assert segunda['ok'] is False and segunda['erro_codigo'] == 'dedup_existente'
    assert len(c.prs) == 1


def test_pr_legado_identico_barrado():
    c = ServidorSimulado()
    c.prs.append({'head': 'zeus/proposta-gh-abc123', 'title': '[Zeus] Ajustar arquivo',
                  'body': 'Proposta antiga\n\nmesma missao\n\nTestes estáticos: OK'})
    r = propor(c)
    assert r['erro_codigo'] == 'dedup_existente' and r['pr'] == 1
    assert len(c.refs) == 0 and len(c.prs) == 1


def test_falha_listagem_fecha_sem_escrever():
    c = ServidorSimulado()
    c.listar_prs_abertos = lambda: (_ for _ in ()).throw(TimeoutError())
    r = propor(c)
    assert r['erro_codigo'] == 'dedup_indisponivel'
    assert not c.refs and not c.prs


def test_branch_orfa_fecha_sem_criar_pr():
    c = ServidorSimulado()
    c.gravar_arquivo = lambda *args: (_ for _ in ()).throw(TimeoutError())
    primeiro = propor(c)
    segundo = propor(c, titulo='Titulo variado')
    assert primeiro['erro_codigo'] == segundo['erro_codigo'] == 'dedup_indisponivel'
    assert len(c.refs) == 1 and not c.prs


def test_timeout_apos_abrir_pr_nao_duplica():
    c = ServidorSimulado()
    abrir = c.abrir_pr_rascunho
    def abre_e_falha(*args):
        abrir(*args)
        raise TimeoutError()
    c.abrir_pr_rascunho = abre_e_falha
    primeiro = propor(c)
    segundo = propor(c, titulo='Outro titulo')
    assert primeiro['erro_codigo'] == 'dedup_indisponivel'
    assert segundo['erro_codigo'] == 'dedup_existente'
    assert len(c.refs) == len(c.prs) == 1

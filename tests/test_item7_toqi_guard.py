import json
import threading
from agentes import zeus_licoes as lic

class Cofre:
    def __init__(self, inicial=None):
        self.lock = threading.Lock()
        self.dados = None if inicial is None else json.dumps(inicial).encode()
        self.n = 0
        self.puts = 0
        self.falhar = False
    def get(self, chave):
        with self.lock:
            return self.dados, str(self.n) if self.dados is not None else None
    def put(self, chave, dados, etag):
        with self.lock:
            self.puts += 1
            if self.falhar:
                raise TimeoutError('resultado desconhecido')
            if etag != (str(self.n) if self.dados is not None else None):
                return 'conflito', None
            self.n += 1
            self.dados = bytes(dados)
            return 'ok', str(self.n)
    def ids(self):
        return {r['id'] for r in json.loads(self.dados or b'[]')}

def registrar(b2, r2, **kwargs):
    return lic.registrar_licao_com_prova(
        lambda k: b2.get(k)[0], lambda k, d: (_ for _ in ()).throw(AssertionError('PUT cego')),
        'problema novo', 'causa nova', 'solucao nova', 'regra nova',
        b2_get_etag=b2.get, b2_put_condicional=b2.put,
        r2_get_etag=r2.get, r2_put_condicional=r2.put, **kwargs)

def test_recusa_backend_atual_antes_de_gravar():
    chamadas = []
    r = lic.registrar_licao_com_prova(lambda k: None, lambda *a: chamadas.append(a),
        'p', 'c', 's', 'r', r2_get_etag=lambda k: (None, None),
        r2_put_condicional=lambda *a: chamadas.append(a))
    assert not r['ok'] and 'CAS condicional' in r['erro']
    assert not chamadas and not any(r['estado_gravacao'].values())

def test_reconcilia_historicos_exclusivos():
    b2 = Cofre([{'id':'B2-ANTIGO','problema':'historia'}])
    r2 = Cofre([{'id':'R2-ANTIGO','problema':'outro'}])
    r = registrar(b2, r2)
    assert r['ok'], r
    assert b2.ids() == r2.ids() == {'B2-ANTIGO','R2-ANTIGO',r['licao']['id']}

def test_preserva_mais_de_200_registros():
    b2 = Cofre([{'id':str(i), 'problema':str(i)} for i in range(205)])
    r2 = Cofre()
    r = registrar(b2,r2)
    assert r['ok'], r
    assert len(b2.ids()) == len(r2.ids()) == 206

def test_conflito_id_previo_nao_grava():
    b2 = Cofre([{'id':'1','problema':'a'}])
    r2 = Cofre([{'id':'1','problema':'b'}])
    r = registrar(b2,r2)
    assert not r['ok'] and b2.puts == r2.puts == 0

def test_falha_b2_depois_r2_e_explicita():
    b2, r2 = Cofre([]), Cofre([])
    b2.falhar = True
    r = registrar(b2,r2)
    assert not r['ok'] and 'parcial' in r['erro']
    assert r['estado_gravacao'] == {'r2_tentado':True, 'b2_tentado':True}
    assert len(r2.ids()) == 1 and not b2.ids()

def test_dois_cas_disputam_mesma_base_sem_perda_no_cofre():
    from agentes.zeus_memoria_cas import gravar_cas_etag
    cofre = Cofre([])
    gate = threading.Barrier(2)
    resultados = []
    def worker(nome):
        primeiro = [True]
        def get(chave):
            resultado = cofre.get(chave)
            if primeiro[0]:
                primeiro[0] = False
                gate.wait(timeout=5)
            return resultado
        resultados.append(gravar_cas_etag(get, cofre.put, 'mock', [{'id':nome}]))
    ts = [threading.Thread(target=worker,args=(nome,)) for nome in ('A','B')]
    for t in ts: t.start()
    for t in ts: t.join(timeout=10)
    assert len(resultados) == 2 and all(r['ok'] for r in resultados)
    assert cofre.ids() == {'A','B'}


def test_gravacao_b2_durante_primeira_copia_deixa_divergencia_detectada():
    # A detecção não é transação: leitor R2-first ainda pode ocultar esse ID.
    b2 = Cofre([{'id':'LEGADO'}])
    r2 = Cofre()
    original = r2.put
    def r2_put_com_corrida(chave, dados, etag):
        atual, versao = b2.get(chave)
        outro = json.loads(atual)
        outro.append({'id':'ESCRITOR-B2'})
        assert b2.put(chave, json.dumps(outro).encode(), versao)[0] == 'ok'
        return original(chave, dados, etag)
    resultado = lic.registrar_licao_com_prova(
        None, None, 'novo', 'causa', 'solucao', 'regra',
        b2_get_etag=b2.get, b2_put_condicional=b2.put,
        r2_get_etag=r2.get, r2_put_condicional=r2_put_com_corrida)
    assert not resultado['ok'] and 'divergentes' in resultado['erro']
    assert 'ESCRITOR-B2' in b2.ids() and 'ESCRITOR-B2' not in r2.ids()


def test_objeto_sem_etag_zero_puts():
    b2, r2 = Cofre([]), Cofre([])
    r = lic.registrar_licao_com_prova(None, None, 'p', 'c', 's', 'r',
        b2_get_etag=lambda k: (b'[]', None), b2_put_condicional=b2.put,
        r2_get_etag=r2.get, r2_put_condicional=r2.put)
    assert not r['ok'] and 'ETag' in r['erro']
    assert b2.puts == r2.puts == 0


def test_leitura_reune_registros_unicos_dos_dois_lados():
    b2 = Cofre([{'id': 'B2-EXCLUSIVO'}])
    r2 = Cofre([{'id': 'R2-EXCLUSIVO'}])
    dados, fonte = lic._carregar_licoes_r2_primeiro(
        lambda k: r2.get(k)[0], lambda k: b2.get(k)[0])
    assert {x['id'] for x in dados} == {'B2-EXCLUSIVO', 'R2-EXCLUSIVO'}
    assert fonte == 'r2+b2'


def test_leitura_recusa_ausencia_ambigua_e_conflito():
    import pytest
    with pytest.raises(RuntimeError):
        lic._carregar_licoes_r2_primeiro(lambda k: b'[]', lambda k: None)
    with pytest.raises(Exception):
        lic._carregar_licoes_r2_primeiro(
            lambda k: b'[{"id":"X","v":1}]',
            lambda k: b'[{"id":"X","v":2}]')
    with pytest.raises(Exception):
        lic._carregar_licoes_r2_primeiro(lambda k: b'[]', lambda k: b'{')

"""Guardas offline da rota legada: sem alegar barreira entre processos."""
import pytest
from agentes import zeus_memoria_camadas as camadas


@pytest.mark.parametrize('estado', ['existe', 'ausente', 'falha', 'parcial_get', 'parcial_put'])
def test_rota_b2_nunca_le_ou_grava_sem_cas(monkeypatch, estado):
    chamadas = []
    def obter(chave):
        chamadas.append(('get', chave))
        if estado == 'ausente':
            raise FileNotFoundError(chave)
        if estado == 'falha':
            raise RuntimeError('rede indisponivel')
        return b'[]'
    def salvar(chave, dados):
        chamadas.append(('put', chave))
        return True
    def importar():
        raise AssertionError('nao deve delegar B2 para rota legada')
    monkeypatch.setattr(camadas, '_carregar_zeus_licoes', importar)
    get = None if estado == 'parcial_put' else obter
    put = None if estado == 'parcial_get' else salvar
    resultado = camadas.registrar_licao_validada(
        get, put, 'erro', 'causa', 'solucao', 'regra',
        {'origem': 'teste', 'resultado': 'aplicada'})
    assert resultado is None
    assert chamadas == []


@pytest.mark.parametrize('conteudo', ['{truncado', '{"nao": "lista"}'])
def test_fallback_local_nao_sobrescreve_corrompido(monkeypatch, tmp_path, conteudo):
    monkeypatch.setattr(camadas, '_carregar_zeus_licoes', lambda: None)
    caminho = tmp_path / 'licoes.json'
    caminho.write_text(conteudo, encoding='utf-8')
    resultado = camadas.registrar_licao_validada(
        None, None, 'erro', 'causa', 'solucao', 'regra',
        {'origem': 'teste', 'resultado': 'aplicada'}, caminho_local=str(caminho))
    assert resultado is None
    assert caminho.read_text(encoding='utf-8') == conteudo


def test_fallback_local_ausente_ainda_registra(monkeypatch, tmp_path):
    monkeypatch.setattr(camadas, '_carregar_zeus_licoes', lambda: None)
    caminho = tmp_path / 'licoes.json'
    resultado = camadas.registrar_licao_validada(
        None, None, 'erro', 'causa', 'solucao', 'regra',
        {'origem': 'teste', 'resultado': 'aplicada'}, caminho_local=str(caminho))
    assert resultado and resultado['problema'] == 'erro'
    assert caminho.is_file()

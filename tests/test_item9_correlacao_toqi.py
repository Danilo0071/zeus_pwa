"""Regressoes de associacao semantica de valores na busca."""
from agentes import zeus_pesquisa_fonte as pesquisa


def test_percentual_de_outra_frase_nao_e_selic():
    texto = 'A Selic segue em avaliacao hoje. O desemprego caiu para 7,2%.'
    assert not pesquisa._trecho_tem_valor(texto, ['selic'])


def test_percentual_de_outra_oracao_nao_e_selic():
    texto = 'A Selic segue em avaliacao, enquanto o desemprego ficou em 7,2%.'
    assert not pesquisa._trecho_tem_valor(texto, ['selic'])


def test_percentual_da_propria_selic():
    assert pesquisa._trecho_tem_valor('A Selic esta em 12,5% ao ano.', ['selic'])


def test_reeleicao_nao_prova_mandato_atual():
    consulta = 'Quem é o presidente atual do Brasil?'
    trecho = ('Lula da Silva foi reeleito presidente do Brasil hoje '
              'para o mandato seguinte.')
    assert not pesquisa._resposta_pessoa_atual(consulta, trecho)


def test_titular_atual_e_aceito():
    consulta = 'Quem é o presidente atual do Brasil?'
    trecho = 'O presidente atual do Brasil é Luiz Inácio Lula da Silva.'
    assert pesquisa._resposta_pessoa_atual(consulta, trecho)

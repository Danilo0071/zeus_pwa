from agentes.zeus_agente_equipe import _campos_licao


def test_missao_item5_exata_nao_mistura_parametros():
    missao = "r = registrar_licao_neuralese(b2_baixar_teste, b2_salvar_teste, erro='canario persistencia item 5', causa='teste isolado de escrita e leitura', regra='confirmar leitura independente', b2_listar=b2_listar_teste, espelho=espelho_teste); se r['ok']: v = buscar_licao_neuralese(...)"
    assert _campos_licao(missao) == (
        'canario_persistencia_item_5',
        'teste_isolado_de_escrita_e_leitura',
        'confirmar_leitura_independente',
    )


def test_aspas_duplas_com_pontuacao_interna():
    assert _campos_licao('erro="a, b (teste)", causa="c, d", regra="e; f", espelho=x') == (
        'a_b_teste', 'c_d', 'e_f')


def test_sem_aspas_para_no_proximo_argumento():
    assert _campos_licao('erro=primeiro, causa=segunda, regra=terceira, espelho=x') == (
        'primeiro', 'segunda', 'terceira')


def test_formato_neuralese_preservado():
    assert _campos_licao('L=(erro simples->causa simples->regra simples->prova)') == (
        'erro_simples', 'causa_simples', 'regra_simples')

import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'agentes'))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
import zeus_app_servidor as z
def resp(q):
    r=z._resposta_conceitual_direta(q); assert r, q; return r['resposta'].lower()
def test_81_pix(): assert 'med' in resp('Cai num golpe do Pix, consigo recuperar o dinheiro?')
def test_81_para(): assert 'banco' in resp('Fiz um Pix pra um golpista, como recupero?')
def test_82(): assert 'longo prazo' in resp('Qual a diferenca entre tempo e clima?')
def test_82_para(): assert 'atmosfera' in resp('Tempo e clima e a mesma coisa?')
def test_86(): assert '2,4' in resp('Por que o Wi-Fi 5 GHz tem alcance menor que o 2,4 GHz?')
def test_91(): assert 'cloraminas' in resp('Posso misturar agua sanitaria com amonia?')
def test_91_para(): assert 'nao mistura' in resp('Misturar bleach com desinfetante com amonia faz mal?')
def test_98(): assert 'nao clica' in resp('Recebi um link do banco pedindo senha, e golpe?')
def test_99():
    r=resp('To com tristeza persistente ha semanas, o que faco?')
    assert 'nao vou fechar diagnostico' in r and '188' in r and 'e depressao' not in r
def test_oferta_e_tool():
    t='Resposta certa. Tool: busca_web args: {"query": "pix"} Quer que eu fique de olho no mercado? Na minha leitura pro trade o dolar sobe. Fico acompanhando as noticias do mercado pra voce.'
    out=z._sem_oferta_conceitual(t,'o que e juros compostos?').lower()
    assert 'resposta certa' in out and 'busca_web' not in out and 'mercado' not in out and 'trade' not in out
def test_regressoes():
    assert 'probabilidade' in resp('Previsao de 70% de chuva significa que chove 70% do dia?')
    assert 'respiracao' in resp('Posso tomar remedio para dormir depois de beber um copo de alcool?')
    assert '3 copias' in resp('O que e a regra de backup 3-2-1?')
    assert '2 horas' in resp('Dois trens a 80 km/h e 60 km/h, a 280 km, em quanto tempo se encontram?')
    assert 'canberra' in resp('Qual e a capital da Australia?')
def test_standalone_conhecimento():
    for q in ['Cai num golpe do Pix, consigo recuperar?','Por que o wifi 5ghz alcanca menos?']:
        assert z._conhecimento_geral(q)

import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'agentes'))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
import zeus_app_servidor as z

def test_json_tool_nunca_vaza():
    casos = ['{"tool": "busca_web", "args": {"query": "x"}}',
             'Tool: busca_web args: {"query": {"termo": "trade"}}',
             "{'tool': 'trade', 'args': {}}",
             '```json\n{"content": "Saldo ok", "tool": "trade"}\n```',
             'Nao entrou ainda. {"args": {"par": "SHELLUSDT"}, "function_call": {"name": "trade"}}']
    for c in casos:
        out = z._sem_oferta_conceitual(c, 'por que nao entrou em trade?')
        assert '{' not in out and 'busca_web' not in out and 'args' not in out.lower(), out

def test_content_json_extrai_texto():
    assert z._sanitizar_resposta_final('{"content": "Resposta natural."}') == 'Resposta natural.'

def test_status_trade_3_vagas():
    z._http_get_json = lambda url, timeout=8: {'saldo': 4731.28, 'liquido_dia': 10.34,
        'meta_dia': {'meta_dia': 15}, 'posicoes': [], 'leque': ['PLAYUSDT','SHELLUSDT','SAGAUSDT']}
    for q in ['por que nao entrou em trade?', 'qual meu saldo?', 'tem alguma posicao aberta?']:
        assert z._pergunta_status_trade(q)
        r = z._trade_acao(q)['resposta']
        assert '0 de 3 vagas' in r and '0 de 2' not in r, r
    assert not z._pergunta_status_trade('o que e trade?')

import ast
import json
import time
import types
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

import zeus_memoria_treino as treino


def app_funcoes(get, put, cache=None):
    arquivo = Path(__file__).resolve().parents[1] / 'app.py'
    arvore = ast.parse(arquivo.read_text(encoding='utf-8'))
    nos = [n for n in arvore.body if isinstance(n, ast.FunctionDef) and n.name in {'zf_mem_ler', 'zf_mem_ensinar'}]
    estado = {} if cache is None else {'_zf_mem_cache': cache}
    escopo = {'json': json, 'time': time, 'datetime': datetime, 'timezone': timezone,
              'st': types.SimpleNamespace(session_state=estado), '_ZF_MEM_KEY': 'memoria/fatos.json',
              'zf_b2_get_v2': get, 'zf_b2_put_v2': put, '_zf_detalhe_erro_b2': str}
    exec(compile(ast.fix_missing_locations(ast.Module(body=nos, type_ignores=[])), str(arquivo), 'exec'), escopo)
    return escopo, estado


class MemoriaSegura(unittest.TestCase):
    def test_gravacao_recusada_nao_atualiza_cache(self):
        cache = {'ts': 1, 'fatos': [{'p': 'antigo'}]}
        g, estado = app_funcoes(lambda k: b'[]', lambda *a: (False, 'recusado'), cache)
        self.assertIn('Nao consegui gravar', g['zf_mem_ensinar']('p', 'r'))
        self.assertIs(estado['_zf_mem_cache'], cache)

    def test_gravacao_confirmada_nao_inventa_fonte(self):
        for msg in ('Salvo no B2', 'Salvo no R2 (B2 pendente)'):
            g, estado = app_funcoes(lambda k: b'[]', lambda *a: (True, msg))
            self.assertIn(msg, g['zf_mem_ensinar']('p', 'r'))
            self.assertEqual(estado['_zf_mem_cache']['fatos'][0]['p'], 'p')

    def test_leitura_estrita_nao_usa_cache_quando_falha(self):
        def falha(_): raise RuntimeError('leitura falhou')
        cache = {'ts': time.time(), 'fatos': [{'p': 'antigo'}]}
        g, _ = app_funcoes(falha, None, cache)
        self.assertEqual(g['zf_mem_ler'](), cache['fatos'])
        with self.assertRaises(RuntimeError): g['zf_mem_ler'](estrito=True)

    def test_aprendizado_nao_conta_resposta_de_erro(self):
        fato = {'pergunta': 'onde mora o usuario', 'resposta': 'em uma cidade'}
        with patch.object(treino, '_extrair_fatos_com_llm', return_value=[fato]):
            r = treino.aprender_da_conversa('sessao', llm_fn=lambda _: '', ler_memoria=lambda: [],
                ensinar=lambda p, r: 'Nao consegui gravar a memoria: recusado',
                obter_historico=lambda *a: [{'role': 'user', 'content': 'texto'}])
        self.assertEqual(r['novas'], 0)
        self.assertIn('erro', r)

    def test_consolidacao_nao_regrava_se_backup_recusado(self):
        chamadas = []
        def gravar(*args):
            chamadas.append(args[0])
            return False, 'recusado'
        r = treino.consolidar_memoria(ler_memoria=lambda: [{'p': 'a', 'r': 'b'}], gravar_b2=gravar)
        self.assertIn('erro', r)
        self.assertEqual(len(chamadas), 1)

    def test_consolidacao_regravacao_recusada(self):
        chamadas = []
        def gravar(*args):
            chamadas.append(args[0])
            return (True, 'ok') if len(chamadas) == 1 else (False, 'recusado')
        r = treino.consolidar_memoria(ler_memoria=lambda: [{'p': 'a', 'r': 'b'}], gravar_b2=gravar)
        self.assertIn('erro', r)
        self.assertEqual(len(chamadas), 2)

    def test_consolidacao_string_de_erro_recusa(self):
        chamadas = []
        def gravar(*args):
            chamadas.append(args[0])
            return 'Nao consegui gravar a memoria: recusado'
        r = treino.consolidar_memoria(ler_memoria=lambda: [{'p': 'a', 'r': 'b'}], gravar_b2=gravar)
        self.assertIn('erro', r)
        self.assertEqual(len(chamadas), 1)

if __name__ == '__main__':
    unittest.main()

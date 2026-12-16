"""A escrita genérica do bot antigo deve recusar a chave canônica."""
import ast
from pathlib import Path


def test_bot_antigo_recusa_chave_antes_da_rede():
    caminho = Path(__file__).resolve().parents[1] / 'bot_telegram.py'
    arvorе = ast.parse(caminho.read_text(encoding='utf-8'))
    funcao = next(n for n in arvorе.body if isinstance(n, ast.FunctionDef) and n.name == 'b2_salvar')
    mod = ast.fix_missing_locations(ast.Module(body=[funcao], type_ignores=[]))
    def nao_autorizar():
        raise AssertionError('chave protegida não pode acessar B2')
    ns = {'b2_authorize': nao_autorizar}
    exec(compile(mod, str(caminho), 'exec'), ns)
    assert ns['b2_salvar']('memoria/licoes.json', {'licoes': []}) is False


def test_bot_antigo_nao_bloqueia_chave_diferente():
    caminho = Path(__file__).resolve().parents[1] / 'bot_telegram.py'
    arvore = ast.parse(caminho.read_text(encoding='utf-8'))
    funcao = next(n for n in arvore.body if isinstance(n, ast.FunctionDef) and n.name == 'b2_salvar')
    mod = ast.fix_missing_locations(ast.Module(body=[funcao], type_ignores=[]))
    chamadas = []
    ns = {'b2_authorize': lambda: chamadas.append(True)}
    exec(compile(mod, str(caminho), 'exec'), ns)
    assert ns['b2_salvar']('outra/chave.json', {}) is False
    assert chamadas == [True]

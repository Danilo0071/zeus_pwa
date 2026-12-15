import ast, pathlib
src=(pathlib.Path(__file__).resolve().parents[1]/"bot_telegram_loop.py").read_text()
tree=ast.parse(src)
fn=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=="_escada_evento_devido"][0]
ns={}; exec(compile(ast.Module(body=[fn],type_ignores=[]),"<f>","exec"),ns)
f=ns["_escada_evento_devido"]
def test_stop_15_prova(): assert f(15.8,14.04,0)==4
def test_abaixo_1r_sem_evento(): assert f(3.51,14.04,0) is None
def test_sem_repetir_faixa(): assert f(15.8,14.04,4) is None
def test_sobe_faixa(): assert f(18.0,14.04,4)==5

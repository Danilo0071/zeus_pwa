import ast
src=open('bot_telegram_loop.py').read(); tree=ast.parse(src)
fn=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='_stop_protecao_1r'][0]
ns={}; exec(compile(ast.Module([fn],[]),'x','exec'),ns); f=ns['_stop_protecao_1r']
R=14.041302
assert abs(f(15.314716583,3.5103255,R)-8.294065583)<1e-6
assert f(13.0,3.5103255,R)==3.5103255
assert abs(f(21.061953,8.294065583,R)-14.041302)<1e-6
assert f(16.0,14.041302,R)==14.041302
print('4/4 PASS')

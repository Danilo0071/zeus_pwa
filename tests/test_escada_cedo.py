import ast, os, unittest
_CAMINHO = '/home/hatch/workspace/escada-cedo/final/bot_telegram_loop.py'
if not os.path.exists(_CAMINHO):
    import pytest
    pytest.skip('depende de caminho externo ausente: ' + _CAMINHO,
                allow_module_level=True)
src=open(_CAMINHO).read()
tree=ast.parse(src); ns={}
for n in tree.body:
 if isinstance(n,ast.FunctionDef) and n.name in ('_stop_cercar_prejuizo','_stop_protecao_1r'):
  exec(compile(ast.Module([n],[]),'x','exec'),ns)
class T(unittest.TestCase):
 def test_cerca_cedo(self):
  f=ns['_stop_cercar_prejuizo']; R=3.655895
  self.assertAlmostEqual(f(-1.30,-3.66,R),-0.50*R)   # -0,36R ja cerca
  self.assertEqual(f(-1.20,-3.66,R),-3.66)            # ruido nao cerca
  self.assertAlmostEqual(f(-1.93,-2.376,R),-0.50*R)   # INJ: pnl<stop novo=fecha
  self.assertEqual(f(-2.0,0.37,R),0.37)               # BE intacto
  self.assertEqual(f(-2.0,-1.0,R),-1.0)               # nunca afasta
 def test_trailing_cedo(self):
  f=ns['_stop_protecao_1r']; R=3.66
  self.assertAlmostEqual(f(0.65*R,-3.66,R),0.30*R)    # arma 0,60R recuo 0,35R
  self.assertEqual(f(0.50*R,-3.66,R),-3.66)
if __name__=='__main__': unittest.main()

import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "agentes"))
import zeus_painel_snapshot as snap
from inventario_duplicacao import inventario
import tempfile, os

class Estrutura(unittest.TestCase):
    def test_vida_no_snapshot_e_bloco(self):
        s = snap.montar_snapshot(saldo=100, posicoes=[{"simbolo":"ENAUSDT"}],
            agora=1797350000, vida={"ts":1797350000,"commit":"abc123","ciclo":7})
        self.assertEqual(s["vida"], {"ts":1797350000,"commit":"abc123","ciclo":7,"posicoes":1})
        self.assertEqual(snap.bloco_do_snapshot(s)["vida"]["commit"], "abc123")
        self.assertIsNotNone(snap.validar_snapshot(s, agora=1797350000))
    def test_vida_ausente_nao_inventa_commit(self):
        s = snap.montar_snapshot(posicoes=None, agora=1797350000)
        self.assertEqual(s["vida"]["commit"], "desconhecido")
        self.assertIsNone(s["vida"]["posicoes"])
    def test_inventario_classifica(self):
        with tempfile.TemporaryDirectory() as d:
            b=os.path.join(d,"b.py"); a=os.path.join(d,"a.py")
            Path(b).write_text("def x():\n return 1\ndef y():\n return 1\n")
            Path(a).write_text("def x():\n return 1\ndef y():\n return 2\n")
            r=inventario(b,a)
            self.assertEqual(r["identicas"],["x"]); self.assertEqual(r["divergentes"],["y"])
    def test_ci_existe(self):
        ci=Path(__file__).resolve().parents[1]/".github/workflows/ci.yml"
        if ci.exists():
            t=ci.read_text(); self.assertIn("py_compile",t)
            self.assertTrue("pytest" in t or "unittest" in t)

if __name__=="__main__": unittest.main()

import unittest

from agentes.zeus_cerca_encolhimento import avaliar_encolhimento

class TestZeusCercaLimites(unittest.TestCase):
    def test_cenarios(self):
        casos = [
            # (atual, novo, delecoes, ok_esperado, erro_esperado)
            (100, 80, 50, True, ""),
            (100, 79, 0, False, "encolhimento"),
            (100, 100, 51, False, "encolhimento"),
            (99, 10, 999, True, ""),
        ]
        for atual, novo, delecoes, ok_esp, erro_esp in casos:
            with self.subTest(atual=atual, novo=novo, delecoes=delecoes):
                resultado = avaliar_encolhimento(atual, novo, delecoes)
                # Verifica chaves esperadas
                self.assertIn("ok", resultado)
                self.assertIn("erro_codigo", resultado)
                self.assertIn("piso", resultado)
                self.assertIn("teto", resultado)
                # Verifica valores
                self.assertEqual(resultado["ok"], ok_esp)
                self.assertEqual(resultado["erro_codigo"], erro_esp)
                self.assertEqual(resultado["piso"], atual)
                self.assertEqual(resultado["teto"], novo)

if __name__ == "__main__":
    unittest.main()

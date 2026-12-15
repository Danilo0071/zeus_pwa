import os
import sys
import unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from agentes.zeus_cerca_encolhimento import avaliar_encolhimento
class TestLimites(unittest.TestCase):
    def test_casos(self):
        casos = [(100, 80, 50, True), (100, 79, 0, False), (200, 170, 51, False), (200, 170, 50, True), (99, 1, 98, True)]
        for a, n, d, esperado in casos:
            self.assertEqual(avaliar_encolhimento(a, n, d)["ok"], esperado, (a, n, d))
if __name__ == "__main__":
    unittest.main()

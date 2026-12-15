import unittest
import datetime
from agentes.zeus_carimbos import carimbar_sinal, carimbar_aprovacao, carimbar_posicao

class TestZeusCarimbos(unittest.TestCase):
    def _expected(self, ms):
        # Arredonda para o segundo mais próximo e converte para datetime UTC
        rounded_ms = int(round(ms / 1000.0)) * 1000
        return datetime.datetime.fromtimestamp(rounded_ms / 1000.0, tz=datetime.timezone.utc)

    def test_carimbar_sinal(self):
        for ms in [0, 999, 1000, 1499, 1500, 1999, 123456789]:
            with self.subTest(ms=ms):
                self.assertEqual(carimbar_sinal(ms), self._expected(ms))

    def test_carimbar_aprovacao(self):
        for ms in [0, 500, 1500, 2500, 3456789]:
            with self.subTest(ms=ms):
                self.assertEqual(carimbar_aprovacao(ms), self._expected(ms))

    def test_carimbar_posicao(self):
        for ms in [0, 1, 999, 1001, 1999, 2001, 987654321]:
            with self.subTest(ms=ms):
                self.assertEqual(carimbar_posicao(ms), self._expected(ms))

if __name__ == "__main__":
    unittest.main()

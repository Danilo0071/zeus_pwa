import unittest
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from agentes.zeus_carimbos import carimbar_sinal_aprovacao_posicao


class TestCarimbarSinalAprovacaoPosicao(unittest.TestCase):
    def test_delta_within_limit(self):
        """Δt de 200 ms deve ser aceito."""
        now_sp = datetime.now(ZoneInfo("America/Sao_Paulo"))
        past = now_sp - timedelta(milliseconds=200)
        iso = past.isoformat()
        delta = carimbar_sinal_aprovacao_posicao(iso)
        self.assertTrue(-1000 <= delta <= 1000)

    def test_delta_out_of_limit_raises(self):
        """Δt de 1500 ms deve gerar ValueError."""
        now_sp = datetime.now(ZoneInfo("America/Sao_Paulo"))
        past = now_sp - timedelta(milliseconds=1500)
        iso = past.isoformat()
        with self.assertRaises(ValueError):
            carimbar_sinal_aprovacao_posicao(iso)


if __name__ == "__main__":
    unittest.main()

import unittest
from datetime import datetime, timezone

from agentes.comando_hora import get_time_in_sao_paulo, SAO_PAULO_TZ


class TestComandoHora(unittest.TestCase):
    def test_conversao_fuso_fixo(self):
        """Um instante UTC fixo deve ser convertido corretamente para o horário de São Paulo.

        Em 15 de março de 2023 o Brasil não estava em horário de verão, portanto o
        offset é UTC‑3. 12:00 UTC → 09:00 America/Sao_Paulo.
        """
        utc_dt = datetime(2023, 3, 15, 12, 0, 0, tzinfo=timezone.utc)
        sp_dt = get_time_in_sao_paulo(utc_dt)
        self.assertEqual(sp_dt.tzinfo, SAO_PAULO_TZ)
        self.assertEqual(sp_dt.hour, 9)
        self.assertEqual(sp_dt.minute, 0)
        self.assertEqual(sp_dt.second, 0)


if __name__ == "__main__":
    unittest.main()

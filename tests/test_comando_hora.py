import unittest
from unittest.mock import patch
from datetime import datetime

from agentes.comando_hora import get_hora_atual, ComandoHora

class TestComandoHora(unittest.TestCase):
    @patch('agentes.comando_hora.datetime')
    def test_get_hora_atual(self, mock_datetime):
        mock_datetime.now.return_value = datetime(2023, 1, 1, 15, 30)
        self.assertEqual(get_hora_atual(), 15)

    @patch('agentes.comando_hora.datetime')
    def test_comando_execute(self, mock_datetime):
        mock_datetime.now.return_value = datetime(2023, 1, 1, 8, 5)
        cmd = ComandoHora()
        self.assertEqual(cmd.execute(), "08:05")

if __name__ == '__main__':
    unittest.main()

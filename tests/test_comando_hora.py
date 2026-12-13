import unittest
from agentes.comando_hora import ComandoHoraBrasilia


class TestComandoHoraBrasilia(unittest.TestCase):
    def test_executar_retorna_string(self):
        resultado = ComandoHoraBrasilia.executar()
        self.assertIsInstance(resultado, str)
        # Verifica formato básico YYYY-MM-DD HH:MM:SS
        partes = resultado.split()
        self.assertRegex(partes[0], r"\d{4}-\d{2}-\d{2}")
        self.assertRegex(partes[1], r"\d{2}:\d{2}:\d{2}")

if __name__ == "__main__":
    unittest.main()

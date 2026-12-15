import unittest
from agentes.zeus_handler import process_message

class TestZeusHandler(unittest.TestCase):
    def test_echo(self):
        self.assertEqual(process_message('olá'), 'Zeus recebeu: olá')

if __name__ == '__main__':
    unittest.main()

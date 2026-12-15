import unittest
from agentes.zeus_ack import ack

class TestAck(unittest.TestCase):
    def test_ack(self):
        self.assertEqual(ack(), "ACK PR #264 - Zeus")

if __name__ == '__main__':
    unittest.main()
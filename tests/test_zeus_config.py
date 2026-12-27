import unittest
from agentes.zeus_config import get_active_providers, VENICE_ENABLED, DEFAULT_PROVIDERS

class TestZeusConfig(unittest.TestCase):
    def test_default_providers(self):
        self.assertListEqual(get_active_providers(), DEFAULT_PROVIDERS)

    def test_venice_disabled_by_default(self):
        self.assertFalse(VENICE_ENABLED)
        # Simular ativação temporária
        original = VENICE_ENABLED
        try:
            # monkey‑patch simples sem usar mock externo
            globals()['VENICE_ENABLED'] = True
            expected = list(DEFAULT_PROVIDERS) + ["Venice"]
            self.assertListEqual(get_active_providers(), expected)
        finally:
            globals()['VENICE_ENABLED'] = original

if __name__ == "__main__":
    unittest.main()

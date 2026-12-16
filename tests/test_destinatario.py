import unittest

# Importa o patch que aplica as modificações ao módulo original
import agentes.zeus_agente_equipe_patch  # noqa: F401
from agentes import zeus_agente_equipe as zeus

class TestDestinatario(unittest.TestCase):
    def test_zeus_ack(self):
        corpo = "**→ Zeus:** mensagem de teste"
        self.assertTrue(zeus.enderecado_ao_zeus(corpo))

    def test_outro_sem_ack(self):
        corpo = "**→ muse:** mensagem que não deve gerar ack"
        self.assertFalse(zeus.enderecado_ao_zeus(corpo))

    def test_ignored_bodies(self):
        # Exemplos simplificados dos corpos que anteriormente geravam ack errado
        corpos = [
            "Algum texto que contém 7770073108 mas não tem seta para Zeus",
            "Outro texto com 7770063817 sem destinatário Zeus"
        ]
        for c in corpos:
            with self.subTest(corpo=c):
                self.assertFalse(zeus.enderecado_ao_zeus(c))

if __name__ == "__main__":
    unittest.main()

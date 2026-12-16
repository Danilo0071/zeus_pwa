import unittest
from agentes.zeus_agente_equipe import comando_equipe


class TestDestinatarioGrupo(unittest.TestCase):
    def test_frase_real_no_grupo(self):
        r = comando_equipe("manda no grupo que o item 9 fechou")
        self.assertIsNotNone(r)
        self.assertEqual(r["destinatario"], "Equipe Zeus")

    def test_na_equipe_e_grupo(self):
        for frase in ("fala na equipe que terminou",
                      "manda pro grupo que terminou",
                      "avisa o grupo que terminou"):
            r = comando_equipe(frase)
            self.assertIsNotNone(r, frase)
            self.assertEqual(r["destinatario"], "Equipe Zeus", frase)

    def test_sem_comando_nao_dispara(self):
        self.assertIsNone(comando_equipe("o grupo esta quieto hoje"))


if __name__ == "__main__":
    unittest.main()

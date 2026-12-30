import os, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from agentes.zeus_persona import montar_prompt, lore_relevante, card, frase_apresentacao

PERGUNTAS = [
    ("quem é você?", "Zeus"), ("e aí zeus, como você tá?", None),
    ("quem sou eu?", "Danilo"), ("quem é a Elaine?", "Elaine"),
    ("qual a temperatura em Ipatinga agora?", "Ipatinga"),
    ("quanto é 15% de 200?", None), ("que horas são?", None),
    ("como tá o trade?", "demo"), ("qual o saldo?", "saldo"),
    ("e as alianças?", "alian"), ("vasculha minha rede", "rede"),
    ("busca na dark web sobre isso", "dark web"),
    ("abre o navegador e entra no GitHub", "computador"),
    ("você errou nisso aí", None), ("você é igual a Muse?", None),
    ("me ajuda com código Python", None), ("toca uma música", None),
    ("o que você lembra de mim?", "Danilo"), ("fala em português", None),
    ("não inventa, me diz a verdade", None),
]

class TestPersona20(unittest.TestCase):
    def test_20_perguntas(self):
        self.assertEqual(len(PERGUNTAS), 20)
        for pergunta, esperado in PERGUNTAS:
            for canal in ("app", "streamlit", "telegram"):
                system, msgs = montar_prompt(pergunta, canal=canal)
                self.assertIn("Zeus", system)
                self.assertIn("pt-BR", system)
                self.assertEqual(msgs[-1]["content"], pergunta)
                if esperado:
                    junto = system + " ".join(lore_relevante(pergunta))
                    self.assertIn(esperado.lower(), junto.lower(), pergunta)
    def test_mesmo_prompt_tres_canais(self):
        a = montar_prompt("quem é você?", canal="app")
        b = montar_prompt("quem é você?", canal="streamlit")
        c = montar_prompt("quem é você?", canal="telegram")
        self.assertEqual(a, b); self.assertEqual(b, c)
    def test_card_e_frase(self):
        self.assertEqual(card()["name"], "Zeus")
        self.assertIn("Danilo Emanuel da Silva", frase_apresentacao())
    def test_lore_so_relevante(self):
        self.assertEqual(lore_relevante("quanto é 2+2?"), [])
        self.assertTrue(lore_relevante("como tá o trade na Binance?"))
    def test_regras_duras(self):
        system, _ = montar_prompt("oi")
        for termo in ("Nunca minta", "demo", "senha"):
            self.assertIn(termo, system)

if __name__ == "__main__":
    unittest.main()

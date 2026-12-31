"""Lote 1 das 60 perguntas (30/12): 14/20, falhas 5,7,8,9,12,19.

Conceito nao cai em clima por palavra solta, nao desambigua, nao
devolve "nao consegui pensar"; salario x inflacao calcula; alias
Spotify Jean e Geovani antiga = Gian & Giovani; fila por turno
dedupe (retry nao cria 2o pedido atrasado).
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__))), "agentes"))

import agentes.zeus_app_servidor as zs


class TestLote1Falhas(unittest.TestCase):
    def _resp(self, pergunta):
        r = zs.resposta_com_prazo(pergunta, owner="teste",
                                  conversa_id="t-" + pergunta[:12])
        self.assertTrue(r.get("final"), r)
        return r["resposta"]

    def test_5_antibiotico_gripe(self):
        r = self._resp("Antibiótico cura gripe?")
        self.assertIn("virus", zs._sem_acento(r))
        self.assertNotIn("nao consegui pensar", zs._sem_acento(r))

    def test_7_ip_privado(self):
        r = self._resp("Quais são as faixas de IP privado mais usadas "
                       "numa rede de casa?")
        for faixa in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"):
            self.assertIn(faixa, r)

    def test_8_metal_madeira_nao_e_clima(self):
        r = self._resp("Por que metal parece mais frio que madeira na "
                       "mesma temperatura?")
        self.assertIn("conduz", zs._sem_acento(r))
        self.assertNotIn("nao conferi o clima", zs._sem_acento(r))

    def test_9_salario_inflacao(self):
        r = self._resp("Se meu salário sobe 5% e a inflação é 8%, "
                       "ganhei ou perdi poder de compra?")
        self.assertIn("Perdeu", r)
        self.assertIn("2,8%", r)

    def test_12_apneia_sem_desambiguacao(self):
        r = self._resp("Quais sinais podem indicar apneia do sono?")
        self.assertIn("ronco", zs._sem_acento(r))
        self.assertNotIn("pra nao chutar", zs._sem_acento(r))

    def test_19_chuva_70_nao_e_clima(self):
        r = self._resp("Se a previsão diz 70% de chance de chuva, "
                       "significa que vai chover 70% do dia?")
        self.assertIn("probabilidade", zs._sem_acento(r))
        self.assertNotIn("nao conferi o clima", zs._sem_acento(r))

    def test_clima_explicito_continua_clima(self):
        local = zs._entendimento_local_v84(
            "como ta o tempo hoje em Ipatinga?", {})
        self.assertEqual(local["intencao"], "clima")

    def test_spotify_alias_gian_giovani(self):
        for frase in ("toca Jean e Geovani antiga no Spotify",
                      "toca Jean Giovanna antiga no Spotify"):
            plano = zs._plano_spotify_composto(frase)
            self.assertIsNotNone(plano, frase)
            self.assertEqual(plano["termo"], "gian & giovani")
            self.assertEqual(plano["tipo"], "melhores")

    def test_fila_turno_dedupe(self):
        pid1 = zs._pedido_novo(owner="dono", conversa_id="turno-x")
        pid2 = zs._pedido_novo(owner="dono", conversa_id="turno-x")
        self.assertEqual(pid1, pid2)
        zs._pedido_concluir(pid1, {"resposta": "ok", "final": True})
        estado, resultado = zs.pedido_status(pid1, owner="dono",
                                             conversa="turno-x")
        self.assertEqual(estado, "completed")
        self.assertEqual(resultado["pedido"], pid1)
        # turno diferente nao recebe a resposta atrasada
        estado2, _ = zs.pedido_status(pid1, owner="dono",
                                      conversa="turno-y")
        self.assertEqual(estado2, "unknown")


if __name__ == "__main__":
    unittest.main()

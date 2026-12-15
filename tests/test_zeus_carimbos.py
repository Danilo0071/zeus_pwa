import unittest
from datetime import datetime, timezone, timedelta
from agentes.zeus_carimbos import (
    carimbar_sinal,
    carimbar_aprovacao,
    carimbar_posicao,
    LIMITE_DT_MS,
)

BASE = datetime(2023, 1, 1, 12, 0, 0, tzinfo=timezone.utc)


class TestZeusCarimbos(unittest.TestCase):
    def test_carimbar_sinal(self):
        sinal = carimbar_sinal(agora=BASE)
        self.assertIn("t_sinal", sinal)
        self.assertIn("t_sinal_sp", sinal)
        self.assertEqual(sinal["t_sinal"], BASE.isoformat())
        # São Paulo em 2023‑01‑01 está em UTC‑3
        sp_expected = BASE.astimezone(
            __import__("zoneinfo").zoneinfo.ZoneInfo("America/Sao_Paulo")
        ).isoformat()
        self.assertEqual(sinal["t_sinal_sp"], sp_expected)

    def test_carimbar_aprovacao_dentro_limite(self):
        sinal = carimbar_sinal(agora=BASE)
        agora_aprov = BASE + timedelta(milliseconds=250)
        aprov = carimbar_aprovacao(sinal["t_sinal"], agora=agora_aprov)
        self.assertEqual(aprov["dt_ms"], 250)
        self.assertTrue(aprov["dentro_limite"])
        self.assertEqual(aprov["t_aprovacao"], agora_aprov.isoformat())

    def test_carimbar_aprovacao_limite_exato(self):
        sinal = carimbar_sinal(agora=BASE)
        agora_aprov = BASE + timedelta(milliseconds=1000)
        aprov = carimbar_aprovacao(sinal["t_sinal"], agora=agora_aprov)
        self.assertEqual(aprov["dt_ms"], 1000)
        self.assertTrue(aprov["dentro_limite"])

    def test_carimbar_aprovacao_fora_limite(self):
        sinal = carimbar_sinal(agora=BASE)
        agora_aprov = BASE + timedelta(milliseconds=1001)
        aprov = carimbar_aprovacao(sinal["t_sinal"], agora=agora_aprov)
        self.assertEqual(aprov["dt_ms"], 1001)
        self.assertFalse(aprov["dentro_limite"])

    def test_carimbar_posicao(self):
        sinal = carimbar_sinal(agora=BASE)
        aprov_dt = BASE + timedelta(milliseconds=250)
        aprov = carimbar_aprovacao(sinal["t_sinal"], agora=aprov_dt)
        # posição será marcada 250 ms depois da aprovação
        agora_pos = aprov_dt + timedelta(milliseconds=250)
        pos = carimbar_posicao(
            t_sinal=sinal["t_sinal"],
            t_aprovacao=aprov["t_aprovacao"],
            preco_entrada=0.0,
            pico=100.0,
            preco_atual=92.0,
            agora=agora_pos,
        )
        self.assertEqual(pos["dt_ms"], 250)
        self.assertEqual(pos["pico"], 100.0)
        self.assertEqual(pos["devolucao_pct"], 8.00)
        self.assertEqual(pos["t_posicao"], agora_pos.isoformat())


if __name__ == "__main__":
    unittest.main()

import unittest
from agentes.zeus_rotina_0700 import montar_resumo_0700


class TestMontarResumo0700(unittest.TestCase):
    def test_completo(self):
        dados = {
            "saldo_usdt": 1234.5,
            "resultado_dia_usdt": 200,
            "meta_dia_usdt": 300,
            "licoes": ["aprender", "ensinar"],
            "posicoes": ["BTC", "ETH"],
        }
        resumo = montar_resumo_0700(dados)
        self.assertIn("Saldo: 1.234,50 USDT", resumo)
        self.assertIn("Resultado do dia: 200,00 USDT", resumo)
        self.assertIn("Meta do dia: 300,00 USDT", resumo)
        self.assertIn("Falta para meta: 100,00 USDT", resumo)
        self.assertIn("Lições: aprender; ensinar", resumo)
        self.assertIn("Posições: BTC; ETH", resumo)

    def test_faltando_dado(self):
        dados = {
            "saldo_usdt": 500,
            "resultado_dia_usdt": 150,
            # meta missing
            "licoes": [],
            "posicoes": ["ADA"],
        }
        resumo = montar_resumo_0700(dados)
        self.assertIn("Meta do dia: sem dado", resumo)
        self.assertIn("Falta para meta: sem dado", resumo)
        self.assertIn("Lições: nenhuma", resumo)
        self.assertIn("Posições: ADA", resumo)

    def test_meta_batida(self):
        dados = {
            "saldo_usdt": 800,
            "resultado_dia_usdt": 300,
            "meta_dia_usdt": 300,
            "licoes": ["feita"],
            "posicoes": [],
        }
        resumo = montar_resumo_0700(dados)
        self.assertIn("Falta para meta: 0,00 USDT", resumo)
        self.assertIn("Posições: nenhuma", resumo)

    def test_resultado_ausente(self):
        resumo = montar_resumo_0700({"meta_dia_usdt": 300})
        self.assertIn("Resultado do dia: sem dado", resumo)
        self.assertIn("Falta para meta: sem dado", resumo)

    def test_numeros_invalidos_nao_viram_meta_calculada(self):
        for chave in ("meta_dia_usdt", "resultado_dia_usdt"):
            for valor in (None, "inválido", "nan", "inf", True):
                with self.subTest(chave=chave, valor=valor):
                    dados = {"meta_dia_usdt": 300, "resultado_dia_usdt": 150}
                    dados[chave] = valor
                    self.assertIn("Falta para meta: sem dado", montar_resumo_0700(dados))

    def test_zero_real_e_valido(self):
        resumo = montar_resumo_0700({"meta_dia_usdt": 300, "resultado_dia_usdt": 0})
        self.assertIn("Falta para meta: 300,00 USDT", resumo)

    def test_entrada_invalida(self):
        resumo = montar_resumo_0700("não é dict")
        self.assertEqual(resumo, "dados inválidos")


if __name__ == "__main__":
    unittest.main()

"""Fronteira FHE 15/12: par novo no leque, filtros ainda nao carregados.

Reproduz os numeros reais do log 19:33 (saldo 4.696, preco 0,01994,
stop 1,60%, margem do plano 20%): antes do fix o sizing devolvia 0
("saldo insuficiente") porque _filtros_simbolo era None; depois carrega
o exchangeInfo uma vez e dimensiona dentro do teto de perda 0,40%.
"""
import ast
import math
import os
import unittest

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _carregar_funcao(carrega=True):
    fonte = open(os.path.join(RAIZ, "bot_telegram_loop.py"),
                 encoding="utf-8").read()
    arvore = ast.parse(fonte)
    no = next(n for n in arvore.body
              if isinstance(n, ast.FunctionDef)
              and n.name == "_calcular_quantidade_demo")
    cache = {}
    chamadas = []

    def carregar(forcar=False, simbolo=None):
        chamadas.append((forcar, simbolo))
        if not carrega:
            return False
        cache[simbolo] = {"qty_dec": 0, "preco_dec": 5,
                          "notional": 5.0, "tick": 0.00001, "step": 1.0}
        return True

    ambiente = {
        "math": math,
        "LEVERAGE": 2,
        "LIQ_BUFFER_FATOR": 3.0,
        "RISCO_R_PCT": 0.0008,
        "RISCO_R_GRANDE_PCT": 0.0030,
        "MAX_CAPITAL_PCT": 0.05,
        "MARGEM_GRANDE_MAX_PCT": 0.10,
        "_filtros_simbolo": lambda s=None: cache.get(s),
        "carregar_filtros_exchange": carregar,
        "_seguro": lambda fn, *a, **k: fn(*a, **k),
        "_fator_risco": lambda *a, **k: 1.0,
    }
    exec(compile(ast.Module(body=[no], type_ignores=[]), "sizing", "exec"),
         ambiente)
    return ambiente["_calcular_quantidade_demo"], cache, chamadas


class TestFheFiltrosSizing(unittest.TestCase):
    def test_fhe_sem_filtros_carrega_e_dimensiona(self):
        calc, cache, chamadas = _carregar_funcao()
        self.assertNotIn("FHEUSDT", cache)
        qtd = calc(4696.21, 0.01994, 1.60, "FHEUSDT", margem_max_pct=20)
        self.assertEqual(chamadas, [(False, "FHEUSDT")])
        self.assertGreater(qtd, 0)
        notional = qtd * 0.01994
        # R normal 0,08% / stop 1,60% = notional ~234,8; margem ~117,4
        self.assertAlmostEqual(notional, 234.81, delta=0.05)
        self.assertAlmostEqual(notional / 2, 117.41, delta=0.05)
        # perda no stop dentro do teto duro 0,40% do saldo (18,78)
        self.assertLessEqual(notional * 0.016, 4696.21 * 0.004)

    def test_filtro_indisponivel_segue_fail_closed(self):
        calc, cache, chamadas = _carregar_funcao(carrega=False)
        qtd = calc(4696.21, 0.01994, 1.60, "FHEUSDT", margem_max_pct=20)
        self.assertEqual(chamadas, [(False, "FHEUSDT")])
        self.assertEqual(qtd, 0.0)

if __name__ == "__main__":
    unittest.main()

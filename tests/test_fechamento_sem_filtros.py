"""LTC 16/12: stop falhou 'filtros indisponiveis' e posicao ficou aberta alem do stop.
Fechamento reduce-only nao pode depender do exchangeInfo; abertura continua bloqueada."""
import ast
import pathlib
import threading
import unittest

SRC = pathlib.Path(__file__).resolve().parents[1] / "bot_telegram_loop.py"


def _carregar():
    tree = ast.parse(SRC.read_text(encoding="utf-8"))
    nomes = {"_qtd_str_sem_filtros", "enviar_ordem", "enviar_ordem_limit"}
    nodes = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in nomes]
    assert len(nodes) == 3, [n.name for n in nodes]
    chamadas = []
    ns = {
        "_filtros_simbolo": lambda simbolo=None: None,
        "_lock_ordens": threading.Lock(),
        "garantir_alavancagem": lambda simbolo=None: True,
        "log": lambda *a: None,
        "BINANCE_SYMBOL": "BTCUSDT",
        "LIMIT_ESPERA_SEG": 1,
        "_ordens_executadas_sessao": 0,
        "binance_request": lambda m, path, params=None, assinado=True: (
            chamadas.append(params) or {"orderId": 1, "executedQty": params["quantity"]}),
    }
    exec(compile(ast.Module(body=nodes, type_ignores=[]), str(SRC), "exec"), ns)
    return ns, chamadas


class TestFechamentoSemFiltros(unittest.TestCase):
    def test_qtd_str(self):
        ns, _ = _carregar()
        self.assertEqual(ns["_qtd_str_sem_filtros"](5.868), "5.868")
        self.assertEqual(ns["_qtd_str_sem_filtros"](-2.50000000), "2.5")

    def test_stop_reduce_only_sem_filtros_envia(self):
        ns, chamadas = _carregar()
        ordem, ok = ns["enviar_ordem"]("SELL", 5.868, reduce_only=True, simbolo="LTCUSDT")
        self.assertTrue(ok)
        self.assertEqual(chamadas[0]["quantity"], "5.868")
        self.assertEqual(chamadas[0]["reduceOnly"], "true")

    def test_abertura_sem_filtros_continua_bloqueada(self):
        ns, chamadas = _carregar()
        ordem, ok = ns["enviar_ordem"]("BUY", 5.868, reduce_only=False, simbolo="LTCUSDT")
        self.assertFalse(ok)
        self.assertEqual(chamadas, [])

    def test_limit_fechamento_cai_para_mercado_sem_filtros(self):
        ns, chamadas = _carregar()
        ordem, ok, q = ns["enviar_ordem_limit"](
            "SELL", 5.868, reduce_only=True, fallback_market=True, simbolo="LTCUSDT")
        self.assertTrue(ok)
        self.assertEqual(q, 5.868)
        self.assertEqual(chamadas[0]["type"], "MARKET")


if __name__ == "__main__":
    unittest.main()

# -*- coding: utf-8 -*-
"""v88h (Toqi 8107258051, #157): o corpo do poll entra na mesma corrida.

Antes: esperarPedido fazia Promise.race(fetch, relogio). O fetch resolve
nos HEADERS; o then limpava o timer de abort e chamava x.json() fora da
corrida. Com o corpo pendurado, o teto do poll e o teto do pedido nao
valiam mais e o cliente ficava esperando.

Agora a leitura e o parse do corpo estao na mesma corrida, com o prazo
restante, o abort vive ate o corpo completar e todo caminho limpa os
timers. Prazo e erro de transporte continuam classificados a parte.

Os testes rodam o esperarPedido REAL de zeus-app-fix.js num harness node
com fetch falso (tests/zeus_voz_corpo_harness.js). So os prazos sao
encolhidos no harness para o teste ser rapido.
"""
import json
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

R = Path(__file__).resolve().parents[1]
HARNESS = R / "tests" / "zeus_voz_corpo_harness.js"
JS = (R / "zeus-app-fix.js").read_text(encoding="utf-8")


def _rodar_harness():
    node = shutil.which("node")
    if not node:
        raise unittest.SkipTest("node ausente: harness do esperarPedido nao roda")
    saida = subprocess.run([node, str(HARNESS)], capture_output=True,
                           text=True, timeout=120)
    if saida.returncode != 0:
        raise AssertionError("harness falhou: %s\n%s" %
                             (saida.returncode, saida.stderr[-2000:]))
    return {(c["modo"], c["comAbortController"]): c
            for c in json.loads(saida.stdout)}


class TestCorpoNaCorrida(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.casos = _rodar_harness()

    def test_corpo_pendurado_respeita_o_teto_e_nao_trava(self):
        """Headers na hora, corpo que nunca chega: o pedido termina no
        teto (prazo), descarta no servidor e nao fica esperando."""
        c = self.casos[("corpoPendurado", True)]
        self.assertEqual(c["entregues"], 0, c)
        self.assertEqual(c["desistencias"], 1, c)
        self.assertEqual(c["desistencia"]["poll_outcome"],
                         "deadline_exceeded", c)
        self.assertGreaterEqual(c["logs"]["jsonIniciados"], 1, c)
        # o abort continuou vivo ate o corpo: ele disparou depois dos headers
        self.assertGreaterEqual(c["logs"]["abortes"], 1, c)
        self.assertLess(c["elapsedMs"], 2000, c)
        self.assertEqual(c["logs"]["descartes"], 1, c)

    def test_prazo_do_pedido_nao_reinicia_a_cada_poll(self):
        """Varios polls dentro de um teto curto: o prazo e o restante,
        nao 1 teto por poll."""
        c = self.casos[("corpoPendurado", True)]
        self.assertGreaterEqual(c["desistencia"]["tentativas"], 2, c)
        self.assertLess(c["elapsedMs"], 2000, c)

    def test_corpo_atrasado_nao_entrega_depois_do_prazo(self):
        c = self.casos[("corpoAtrasado", True)]
        self.assertEqual(c["entregues"], 0, c)
        self.assertEqual(c["desistencia"]["poll_outcome"],
                         "deadline_exceeded", c)
        self.assertLess(c["elapsedMs"], 2000, c)

    def test_sem_abortcontroller_tambem_para_no_prazo(self):
        """Fallback: sem AbortController o relogio sozinho segura o
        corpo pendurado; nada quebra e nada fica pendurado."""
        c = self.casos[("corpoPendurado", False)]
        self.assertEqual(c["entregues"], 0, c)
        self.assertEqual(c["desistencias"], 1, c)
        self.assertEqual(c["desistencia"]["poll_outcome"],
                         "deadline_exceeded", c)
        self.assertGreaterEqual(c["logs"]["jsonIniciados"], 1, c)
        self.assertLess(c["elapsedMs"], 2000, c)
        self.assertEqual(c["logs"]["descartes"], 1, c)

    def test_resposta_normal_continua_entregando(self):
        c = self.casos[("normal", True)]
        self.assertEqual(c["desistencias"], 0, c)
        self.assertEqual(c["entregues"], 1, c)
        self.assertEqual(c["logs"]["entregues"][0]["resposta"], "oi")
        self.assertEqual(c["logs"]["abortes"], 0, c)

    def test_erro_de_transporte_mantem_a_classificacao(self):
        c = self.casos[("transporte", True)]
        self.assertEqual(c["entregues"], 0, c)
        self.assertEqual(c["desistencia"]["poll_outcome"],
                         "transport_error", c)
        self.assertEqual(c["logs"]["descartes"], 1, c)
        # prazo e transporte continuam motivos distintos
        prazo = self.casos[("corpoPendurado", True)]
        self.assertNotEqual(prazo["desistencia"]["poll_outcome"],
                            c["desistencia"]["poll_outcome"])


class TestFonteDoEsperarPedido(unittest.TestCase):
    """Checagem direta no fonte: o que o Toqi apontou nao pode voltar."""

    def test_corpo_lido_dentro_da_corrida(self):
        i = JS.index("function esperarPedido(")
        j = JS.index("window.__zeusFixEsperarPedido=esperarPedido;", i)
        trecho = JS[i:j]
        self.assertIn("if(x.json){return x.json();}", trecho)
        # a leitura do corpo nao pode ficar depois do race
        self.assertNotIn("}).then(function(x){if(to)clearTimeout(to);", trecho)
        self.assertIn("Promise.race([corpo,relogio])", trecho)

    def test_todos_os_timers_sao_limpos(self):
        i = JS.index("function esperarPedido(")
        j = JS.index("window.__zeusFixEsperarPedido=esperarPedido;", i)
        trecho = JS[i:j]
        self.assertIn("function fecharCorrida()", trecho)
        self.assertIn("clearTimeout(toRelogio)", trecho)
        # os dois caminhos da corrida limpam
        self.assertEqual(trecho.count("fecharCorrida();"), 2, trecho)


if __name__ == "__main__":
    unittest.main(verbosity=2)

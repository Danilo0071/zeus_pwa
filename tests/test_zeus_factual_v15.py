# v15: prazo total na busca factual (chat nao fica mudo minutos).
import os
import sys
import threading
import time
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "agentes"))

from agentes import zeus_factual as fat


# v87: sinal em vez de dormir de verdade. O teste mede o prazo, nao o sleep.
_LENTO_SOLTO = threading.Event()
_LENTO_TERMINOU = threading.Event()


def _lento(consulta):
    _LENTO_SOLTO.wait(10)
    _LENTO_TERMINOU.set()
    return {"ok": False, "erro": "lento"}


class TestPrazoBusca(unittest.TestCase):
    def test_ouro_lento_responde_curto_no_prazo(self):
        _LENTO_SOLTO.clear()
        _LENTO_TERMINOU.clear()
        try:
            inicio = time.monotonic()
            resp = fat.responder(
                "Qual o valor do ouro em Ipatinga",
                pesquisar=_lento, formatar=lambda r: "",
                buscar_local=lambda *a: [], chat_id="v15", prazo_seg=0.2)
            self.assertLess(time.monotonic() - inicio, 1.0)
            self.assertIn("Não conferi o valor do ouro agora", resp)
            self.assertNotIn("Facebook", resp)
            self.assertNotIn("número conferido", resp)
            self.assertFalse(_LENTO_TERMINOU.is_set())
        finally:
            _LENTO_SOLTO.set()

    def test_busca_nao_empilha_sem_teto(self):
        # Uma busca em andamento (aguardando dentro do prazo): a
        # segunda nao espera na fila, responde curto na hora.
        _LENTO_SOLTO.clear()
        _LENTO_TERMINOU.clear()
        largou = threading.Event()

        def fundo_lento(consulta):
            largou.set()
            return _lento(consulta)

        fundo = threading.Thread(
            target=lambda: fat.responder(
                "Qual o valor do ouro em Ipatinga",
                pesquisar=fundo_lento, formatar=lambda r: "",
                buscar_local=lambda *a: [], chat_id="v15", prazo_seg=1.0),
            daemon=True)
        fundo.start()
        try:
            self.assertTrue(largou.wait(2.0), "busca de fundo nao comecou")
            self.assertFalse(_LENTO_TERMINOU.is_set())
            inicio = time.monotonic()
            resp = fat.responder("Qual o valor do ouro em Ipatinga",
                                 pesquisar=_lento, formatar=lambda r: "",
                                 buscar_local=lambda *a: [], chat_id="v15",
                                 prazo_seg=5)
            # Sem fila: nao soma os 2 s de espera nem o prazo de 5 s.
            self.assertLess(time.monotonic() - inicio, 0.5)
            self.assertIn("Não conferi", resp)
            self.assertFalse(_LENTO_TERMINOU.is_set())
        finally:
            _LENTO_SOLTO.set()
            fundo.join(3)

    def test_busca_rapida_sem_regressao(self):
        resp = fat.responder(
            "Qual o valor do ouro em Ipatinga",
            pesquisar=lambda c: {"ok": False, "erro": "sem itens"},
            formatar=lambda r: "",
            buscar_local=lambda *a: [{"nome": "Joalheria Teste"}],
            chat_id="v15", prazo_seg=5)
        self.assertIn("Joalheria Teste", resp)
        self.assertIn("sem preço conferido", resp)


if __name__ == "__main__":
    unittest.main()

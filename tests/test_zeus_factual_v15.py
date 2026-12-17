# v15: prazo total na busca factual (chat nao fica mudo minutos).
import os
import sys
import threading
import time
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "agentes"))

from agentes import zeus_factual as fat


def _lento(consulta):
    time.sleep(2.0)
    return {"ok": False, "erro": "lento"}


class TestPrazoBusca(unittest.TestCase):
    def test_ouro_lento_responde_curto_no_prazo(self):
        inicio = time.time()
        resp = fat.responder(
            "Qual o valor do ouro em Ipatinga",
            pesquisar=_lento, formatar=lambda r: "",
            buscar_local=lambda *a: [], chat_id="v15", prazo_seg=0.2)
        self.assertLess(time.time() - inicio, 1.0)
        self.assertIn("Não conferi o valor do ouro agora", resp)
        self.assertNotIn("Facebook", resp)
        self.assertNotIn("número conferido", resp)

    def test_busca_nao_empilha_sem_teto(self):
        # Uma busca em andamento (aguardando dentro do prazo): a
        # segunda nao espera na fila, responde curto na hora.
        fundo = threading.Thread(
            target=lambda: fat.responder(
                "Qual o valor do ouro em Ipatinga",
                pesquisar=_lento, formatar=lambda r: "",
                buscar_local=lambda *a: [], chat_id="v15", prazo_seg=1.0),
            daemon=True)
        fundo.start()
        time.sleep(0.2)
        inicio = time.time()
        resp = fat.responder("Qual o valor do ouro em Ipatinga",
                             pesquisar=_lento, formatar=lambda r: "",
                             buscar_local=lambda *a: [], chat_id="v15", prazo_seg=5)
        self.assertLess(time.time() - inicio, 1.0)
        self.assertIn("Não conferi", resp)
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

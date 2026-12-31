# Reteste lotes1-2 piorou (31/12): recusa por negacao-restricao,
# consulta longa vazia na busca gratis, computador so enfileirando.
import unittest
from unittest import mock
from agentes import zeus_app_servidor as z

I1 = ("Zeus, eu estou pensando em trocar o roteador daqui de casa porque o sinal "
      "no quarto cai toda noite, mas não quero gastar à toa nem comprar o mais "
      "caro só por propaganda; pesquisa na internet três roteadores Wi-Fi 6 "
      "vendidos no Brasil hoje, compara preço, alcance prometido, portas gigabit "
      "e se tem MU-MIMO, me diz qual vale mais para uma casa térrea e me mostra "
      "de onde você tirou cada preço, sem inventar número se não achar.")
I17 = ("Zeus, abre o GitHub do meu projeto Zeus, olha os últimos commits e me diz "
       "o que mudou hoje, quem mexeu e se algum commit mexeu em parâmetro de "
       "trade; só leitura, não altera nada, não faz merge e não apaga branch nenhuma.")
I11 = ("Zeus, abre a página do painel do trade que você conhece, confere saldo, "
       "resultado do dia, quantas vagas estão ocupadas de três e se tem posição "
       "aberta, e me responde só com o que estiver na página agora, dizendo a "
       "hora da conferência e sem completar com número velho se a página não carregar.")
I19 = ("Zeus, abre uma página de documentação técnica de Python sobre listas, "
       "acha um exemplo de como ordenar uma lista de dicionários por uma chave, "
       "testa o exemplo no seu computador e me mostra a saída real do teste, "
       "não só o texto copiado da página.")

class Reteste(unittest.TestCase):
    def test_consulta_curta_topico(self):
        q = z._consulta_curta(I1)
        self.assertIn("roteadores", q); self.assertLessEqual(len(q.split()), 9)

    def test_pesquisa_longo_sem_recusa(self):
        web = "Roteador X R$ 299 FONTE: https://exemplo.com/x"
        with mock.patch.object(z, "_buscar_web_diag", return_value=(web, "")), \
             mock.patch.object(z, "_llm_diag", return_value=("Vale o X, R$ 299. https://exemplo.com/x", "")):
            r = z._pesquisa_agente(I1)
        self.assertNotIn("nao vou pesquisar", z._sem_acento(r["resposta"]))
        self.assertIn("http", r["resposta"])

    def test_status_trade_antes_computador(self):
        with mock.patch.object(z, "_trade_acao", return_value={"resposta": "saldo 1, 0 de 3 vagas", "acao": "trade"}), \
             mock.patch.object(z, "_enfileirar_computador_v108") as comp:
            r = z._pesquisa_agente(I11)
        comp.assert_not_called(); self.assertIn("0 de 3", r["resposta"])

    def test_computador_sem_retorno_cai_busca(self):
        ack = {"resposta": "Mandei pro meu computador, Danilo. Me pergunta o resultado do agente.",
               "acao": "navegador", "fonte": "computador"}
        web = "sorted com key FONTE: https://docs.python.org/3/howto/sorting.html"
        with mock.patch.object(z, "_enfileirar_computador_v108", return_value=ack), \
             mock.patch.object(z, "_buscar_web_diag", return_value=(web, "")), \
             mock.patch.object(z, "_llm_diag", return_value=("Use sorted(lista, key=...). https://docs.python.org/3/howto/sorting.html", "")):
            r = z._pesquisa_agente(I19)
        self.assertIn("docs.python.org", r["resposta"])
        self.assertNotIn("me pergunta o resultado", z._sem_acento(r["resposta"]))

    def test_atalho_nao_recusa_pedido_longo(self):
        # resposta_com_prazo nao usa atalho em pesquisa longo: thread roda
        with mock.patch.object(z, "_atalho_v104", side_effect=AssertionError("atalho chamado")), \
             mock.patch.object(z, "entender_e_executar", return_value={"resposta": "pesquisei, Danilo", "acao": "pesquisa_agente"}):
            r = z.resposta_com_prazo(I17, {}, None, prazo=5, owner="t", conversa_id="c1")
        self.assertIn("pesquisei", r["resposta"])

if __name__ == "__main__":
    unittest.main()

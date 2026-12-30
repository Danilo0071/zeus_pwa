import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from agentes.zeus_toolcall import (FERRAMENTAS, executar_loop,
                                   montar_mensagens, normalizar_historico)

HIST = [{"role": "user", "content": "meu cachorro chama Rex"},
        {"role": "assistant", "content": "Anotado, Danilo."},
        {"role": "lixo", "content": "ignora"}]

class TestToolcall(unittest.TestCase):
    def test_historico_e_ferramentas(self):
        msgs = montar_mensagens("qual o nome dele?", HIST, "PERSONA")
        self.assertEqual([m["role"] for m in msgs],
                         ["system", "user", "assistant", "user"])
        self.assertIn("PERSONA", msgs[0]["content"])
        self.assertIn("Rex", msgs[1]["content"])  # 'dele' resolve pelo histórico
        nomes = [f["function"]["name"] for f in FERRAMENTAS]
        self.assertEqual(nomes, ["relogio", "calculadora", "clima", "navegador", "github", "leitura_pagina", "pesquisa_tor_aberta", "busca_web", "ler_memoria"])
        for f in FERRAMENTAS:
            self.assertTrue(len(f["function"]["description"]) > 40)

    def test_so_responde_sem_ferramenta(self):
        r = executar_loop("oi", HIST, lambda m, f: {"content": "Fala, Danilo."}, {})
        self.assertEqual(r["resposta"], "Fala, Danilo.")
        self.assertEqual(r["passos"], [])

    def test_loop_ferramenta_resultado_resposta(self):
        roteiro = iter([
            {"tool_calls": [{"function": {"name": "busca_web",
                            "arguments": '{"consulta": "cotação dólar hoje"}'}}]},
            {"content": "Dólar a R$ 5,40 hoje, Danilo."}])
        vistos = []
        def llm(m, f):
            vistos.append(m); return next(roteiro)
        r = executar_loop("quanto tá o dólar?", HIST, llm,
                          {"busca_web": lambda a: "USD/BRL 5,40"})
        self.assertEqual(r["passos"][0]["resultado"], "USD/BRL 5,40")
        self.assertIn("5,40", r["resposta"])
        self.assertEqual(vistos[1][-1]["role"], "tool")  # resultado voltou ao LLM

    def test_json_texto_provedor_sem_fc(self):
        roteiro = iter([{"content": '{"ferramenta": "clima", "args": {"cidade": "Ipatinga"}}'},
                        {"content": "30 graus em Ipatinga."}])
        r = executar_loop("e o calor?", [], lambda m, f: next(roteiro),
                          {"clima": lambda a: "30,3C"})
        self.assertEqual(r["passos"][0]["ferramenta"], "clima")

    def test_acao_seria_pede_confirmacao(self):
        llm = lambda m, f: {"tool_calls": [{"function": {
            "name": "navegador_computador",
            "arguments": {"tarefa": "apagar arquivo e fazer login"}}}]}
        executou = []
        r = executar_loop("apaga lá", [], llm,
                          {"navegador_computador": lambda a: executou.append(1)})
        self.assertEqual(r["acao"], "aguardando_confirmacao")
        self.assertEqual(executou, [])

    def test_limite_e_erro_ferramenta(self):
        llm = lambda m, f: {"tool_calls": [{"function": {
            "name": "busca_web", "arguments": {"consulta": "x"}}}]}
        def boom(a): raise RuntimeError("rede caiu")
        r = executar_loop("busca", [], llm, {"busca_web": boom}, max_passos=2)
        self.assertEqual(r["acao"], "limite_passos")
        self.assertIn("rede caiu", r["passos"][0]["resultado"])

if __name__ == "__main__":
    unittest.main()


def test_molde_ferramentas_e_autonomia():
    from agentes import zeus_toolcall as tc
    nomes = {f['function']['name'] for f in tc.FERRAMENTAS}
    assert {'relogio','calculadora','clima','navegador','github','leitura_pagina','pesquisa_tor_aberta'} <= nomes
    assert all(len(f['function']['description']) > 40 for f in tc.FERRAMENTAS)
    assert 'parceiro' in tc.PERSONALIDADE_AUTONOMIA and '20 passos' in tc.PERSONALIDADE_AUTONOMIA
    assert 'frases curtas' in tc.PROMPT_VOZ and 'markdown' in tc.PROMPT_VOZ
    msgs = tc.montar_mensagens('oi', [{'role':'user','content':'antes'}])
    assert 'antes' in str(msgs) and 'parceiro' in msgs[0]['content']

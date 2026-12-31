import agentes.zeus_app_servidor as z
def test_consultas_intencao():
    assert "roteador wifi 6" in z._consultas_intencao("pesquisa tres roteadores Wi-Fi 6 no Brasil compara preco")[0]
    assert "salario minimo" in z._consultas_intencao("busca salario minimo ano que vem valor")[0]
def test_rank_penaliza_cripto_e_exige_url():
    r=z._rank_resultados("roteador wifi 6 preco",[
      {"titulo":"Bitcoin cripto sobe","url":"https://x.com/a","trecho":"cripto"},
      {"titulo":"Roteador wifi 6 preco","url":"https://loja.com/r","trecho":"wifi"},
      {"titulo":"sem url roteador","url":"","trecho":""}])
    assert r and r[0]["url"]=="https://loja.com/r"
def test_fonte_vazia_removida():
    assert "FONTE:" not in z._limpar_fonte_vazia("resposta\nFONTE: \nFONTE: dominio.com")
    assert "https://a.com" in z._limpar_fonte_vazia("x\nFONTE: https://a.com")
def test_docs_local_saida_real():
    r=z._docs_python_local(); assert "Beto" in r["resposta"] and "docs.python.org" in r["resposta"]
def test_sem_ack_fila_na_pesquisa(monkeypatch=None):
    orig=z._buscar_rank; orig_llm=z._llm_diag
    z._buscar_rank=lambda t:[{"titulo":"Roteador wifi 6","url":"https://loja.com/r","trecho":"preco"}]
    z._llm_diag=lambda *a,**k:("Mandei pro meu computador. Me pergunta o resultado do agente.",None)
    try:
        r=z._pesquisa_agente("Zeus, pesquisa na internet tres roteadores Wi-Fi 6 vendidos no Brasil hoje, compara preco e me mostra a fonte de cada um sem inventar")
        assert "computador" not in r["resposta"].lower() and "https://loja.com/r" in r["resposta"]
    finally:
        z._buscar_rank=orig; z._llm_diag=orig_llm
if __name__=="__main__":
    test_consultas_intencao();test_rank_penaliza_cripto_e_exige_url();test_fonte_vazia_removida();test_docs_local_saida_real();test_sem_ack_fila_na_pesquisa();print("5/5")

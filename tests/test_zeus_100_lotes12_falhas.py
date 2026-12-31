import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'agentes'))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
import zeus_app_servidor as z

LONGO = ("Zeus, eu estou pensando em trocar o roteador daqui de casa porque "
         "o sinal cai toda noite; pesquisa na internet tres roteadores "
         "Wi-Fi 6 vendidos no Brasil hoje, compara preco e me mostra de "
         "onde voce tirou cada preco, sem inventar numero se nao achar.")

def test_pedido_longo_pesquisa_rota_propria():
    assert z._pedido_pesquisa_longo(LONGO)
    assert not z._pedido_pesquisa_longo("qual meu saldo?")

def test_pesquisa_agente_com_fonte_e_sem_recusa():
    z._buscar_web_diag = lambda t: ("Roteador X R$ 299 FONTE: https://loja.exemplo/x", "")
    z._llm_diag = lambda m, tokens=900, classe="conversa": (
        "Achei o Roteador X por R$ 299, Danilo. FONTE: https://loja.exemplo/x", "")
    r = z._pesquisa_agente(LONGO)
    assert "299" in r["resposta"] and "https://" in r["resposta"]
    assert "nao consigo pesquisar" not in z._sem_acento(r["resposta"])

def test_pesquisa_sem_fonte_honesto_sem_inventar():
    z._buscar_web_diag = lambda t: ("", "fontes nao responderam")
    r = z._pesquisa_agente(LONGO)
    assert "nao vou inventar" in z._sem_acento(r["resposta"])

def test_consulta_generica_sem_cripto():
    q = z._consulta_noticia("governo vai liberar beneficio novo para MEI, isso existe?")
    assert "cripto" not in q and "bitcoin" not in q

def test_exec_toolcall_nao_vaza_erro_interno():
    def boom(a, b, c, d):
        raise TypeError("_enfileirar_computador_v108 missing 3 required positional arguments")
    out = z._exec_toolcall(boom, "x")
    assert "missing" not in out and "_enfileirar" not in out

def test_computador_assinatura_correta():
    chamou = {}
    class ZC:
        @staticmethod
        def acordar_codespace():
            chamou["acordou"] = True
            return True
        @staticmethod
        def pedir_ferramenta_computador(t, ferramenta, extra, origem="app"):
            chamou["args"] = (t, ferramenta, extra, origem)
            return {"resposta": "Mandei pro computador.", "job_id": "ZC-1"}
    z._importar_v108 = lambda modulo: ZC
    r = z._enfileirar_computador_v108("abre a pagina", "navegador", {}, "navegador")
    assert chamou["acordou"] and chamou["args"][1] == "navegador"
    assert r["resposta"] and "missing" not in r["resposta"]

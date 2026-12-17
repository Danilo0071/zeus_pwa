# Frases exatas do teste vivo Danilo 17/12 11:58-12:01.
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from agentes.zeus_implanta import detectar_pedido
from agentes import zeus_factual as fat

JOALHERIA="Faz uma buscas nas joalherias e me diga qual Vende aliança de ouro mas barato"
ROUPA="Qual a melhor loja de roupa de marca em Ipatinga"
GUINCHO="Número de guincho em Ipatinga"

def test_joalheria_nao_e_implantacao():
    assert detectar_pedido(JOALHERIA) is None
    assert detectar_pedido("Zeus, faz uma busca nas joalherias de Ipatinga") is None

def test_implantacao_real_continua():
    assert detectar_pedido("faz um botao de plugin no app")
    assert detectar_pedido("implanta um conector novo no telegram")

def test_roupa_e_guincho_sao_busca_local():
    assert fat.eh_busca_local(ROUPA)
    assert fat.eh_busca_local(GUINCHO)
    assert fat.termo_local(GUINCHO)=="guincho"

def test_falha_prazo_local_nunca_generica():
    for frase,termo in ((ROUPA,"roupa"),(GUINCHO,"guincho")):
        resp=fat._falha_prazo(frase)
        assert termo in resp and "Ipatinga MG" in resp
        assert "Marketplace:" in resp
        assert resp.strip()!="Não conferi isso agora. Quer que eu tente de novo?"

def test_erro_github_nao_vaza():
    src=open(os.path.join(os.path.dirname(__file__),"..","agentes",
             "zeus_autonomia_total.py"),encoding="utf-8").read()
    assert 'str(r.get("erro"))' not in src
    assert "rate limit" not in src.lower()


def test_guincho_nao_e_followup_do_chaveiro():
    fat._salvar_contexto("chat-teste","Chaveiro mais perto em patinga",
                         "Chaveiro X: (31) 90000-0000")
    assert fat.eh_followup_contexto(GUINCHO,"chat-teste") is None

if __name__=="__main__":
    for nome,fn in sorted(list(globals().items())):
        if nome.startswith("test_"):
            fn(); print("PASS",nome)

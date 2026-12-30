
from agentes.zeus_ferramentas_internas import ferramenta_interna
from agentes import zeus_procedimentos as proc
def test_relogio_e_calculadora_sem_llm():
    r = ferramenta_interna("que horas sao")
    assert r and r["llm"] is False and "Brasilia" in r["resposta"]
    c = ferramenta_interna("quanto e 12 x 8 + 4")
    assert c and "100" in c["resposta"] and c["fonte"] == "calculadora_interna"
def test_contato_sem_fonte_autorizada_bloqueia():
    r = ferramenta_interna("qual o numero de uma pessoa proxima")
    assert r and "Bloqueio exato" in r["resposta"] and r["llm"] is False
def test_procedimento_reaproveita_parafrase():
    proc.registrar("qual a distancia da Terra a Lua", "A distancia media da Terra a Lua e cerca de 384.400 km.", ferramenta="busca_web", passos=["busca_web"], criterio="valor com fonte")
    r = proc.buscar("quantos quilometros tem da Terra ate a Lua")
    assert r and "384.400" in r["resposta"] and r["llm"] is False
    assert proc.metricas()["procedimento_cache"] >= 1
    assert proc.metricas()["tokens_economizados"] >= 1

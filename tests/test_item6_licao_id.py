import json
from agentes.zeus_agente_equipe import AgenteEquipe

def run(reg):
    class Aut:
        def __init__(s): s.n=0
        def propor(s,*a):
            s.n+=1
            return ({"ok":False,"erro_codigo":"testes_estaticos","erros":["fora allowlist"]}
                    if s.n==1 else {"ok":True,"pr":999,"pr_url":"u","branch":"b"})
    prompts=[]; saidas=[json.dumps({"titulo":"t","arquivos":{"prova_item6.txt":"x"}}),
                        json.dumps({"titulo":"t","arquivos":{"agentes/zeus_prova_item6.py":"VALOR=1"}})]
    def llm(p): prompts.append(p); return saidas.pop(0)
    a=AgenteEquipe({},lambda *x:{},llm,autonomia=Aut(),registrar_licao=lambda **kw: reg)
    msgs=[]; a._comentar=lambda m,cid=0: msgs.append(m); a._ack=lambda cid=0:None
    assert a._tarefa("prova item6","Buffy",1)=="tarefa_pr",msgs
    return prompts,msgs

def test_cadeia_retry_com_prova_sanitizada():
    prompts,msgs=run({"ok":True,"fonte":"r2","id":"LC-20261215-204600-ABCD","neuralese":"erro->regra"})
    assert "erro->regra" in prompts[1]
    assert "Licao usada no retry, prova: ok=True fonte=r2 id=LC-20261215-204600-ABCD" in msgs[-1]

def test_prova_invalida_nao_vaza():
    for reg in ({"ok":True,"fonte":"evil","id":"LC-20261215-204600-ABCD","neuralese":"x"},
                {"ok":True,"fonte":"r2","id":"segredo","neuralese":"x"},
                {"ok":False,"fonte":"r2","id":"LC-20261215-204600-ABCD","neuralese":"x"}):
        _,msgs=run(reg)
        assert "Licao usada no retry" not in msgs[-1]
        assert "segredo" not in msgs[-1] and "evil" not in msgs[-1]

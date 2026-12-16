"""Item 6: falha da gravacao da licao aparece sanitizada no comentario."""
import json

from agentes.zeus_agente_equipe import AgenteEquipe


def test_erro_visivel_sanitizado():
    class Aut:
        n = 0

        def propor(s, *a):
            s.n += 1
            if s.n == 1:
                return {"ok": False, "erro_codigo": "testes_estaticos",
                        "erros": ["fora allowlist"]}
            return {"ok": True, "pr": 9, "pr_url": "u", "branch": "b"}

    saidas = iter([
        json.dumps({"titulo": "t", "arquivos": {"prova.txt": "x"}}),
        json.dumps({"titulo": "t",
                    "arquivos": {"agentes/zeus_prova.py": "V=1"}})])
    reg = {"ok": False, "fonte": "r2", "erro": "cofre fora token=segredo123"}
    ag = AgenteEquipe({}, lambda *x: {"id": 1}, lambda p: next(saidas),
                      autonomia=Aut(), registrar_licao=lambda **k: reg)
    msgs = []
    ag._comentar = lambda m, cid=0: msgs.append(m)
    ag._ack = lambda cid=0: None
    assert ag._tarefa("prova item6", "Buffy", 1) == "tarefa_pr", msgs
    falha = [m for m in msgs if "Licao nao gravada no cofre" in m]
    assert falha and "ok=False" in falha[0] and "cofre fora" in falha[0]
    assert "segredo123" not in falha[0]
    assert "Licao usada no retry" not in msgs[-1]

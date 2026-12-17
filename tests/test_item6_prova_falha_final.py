"""Item 6: prova da licao aparece tambem quando o retry falha."""
import json

from agentes.zeus_agente_equipe import AgenteEquipe


def _agente(reg):
    class Aut:
        def propor(s, *a):
            return {"ok": False, "erro_codigo": "fora_fluxo",
                    "erros": ["fora_fluxo"]}

    saidas = iter([
        json.dumps({"titulo": "t", "arquivos": {"prova.txt": "x"}}),
        json.dumps({"titulo": "t", "arquivos": {"prova.txt": "y"}})])
    ag = AgenteEquipe({}, lambda *x: {"id": 1}, lambda p: next(saidas),
                      autonomia=Aut(), registrar_licao=reg)
    msgs = []
    ag._comentar = lambda m, cid=0: msgs.append(m)
    ag._ack = lambda cid=0: None
    return ag, msgs


def test_prova_da_licao_no_comentario_final():
    reg = {"ok": True, "fonte": "b2", "id": "LC-20261215-123456-ABCD",
           "neuralese": "LIC|erro>regra"}  # item8: prova exige texto
    ag, msgs = _agente(lambda **k: reg)
    assert ag._tarefa("prova item6", "Buffy", 1) == "tarefa_erro", msgs
    assert "Licao usada no retry, prova: ok=True fonte=b2 id=LC-" in msgs[-1]


def test_falha_da_licao_no_comentario_final():
    ag, msgs = _agente(lambda **k: None)
    assert ag._tarefa("prova item6", "Buffy", 1) == "tarefa_erro", msgs
    assert "Licao do retry NAO provada:" in msgs[-1]
    assert "registrar_licao ausente" in msgs[-1]

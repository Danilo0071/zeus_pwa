"""Item 6: segredo por sentinela nao pode sair em nenhum comentario."""
import json

from agentes.zeus_agente_equipe import AgenteEquipe


def _roda(reg, estado=None):
    saidas = iter([
        json.dumps({"titulo": "t", "arquivos": {"prova.txt": "x"}}),
        json.dumps({"titulo": "t", "arquivos": {"prova.txt": "y"}})])

    class Aut:
        def propor(s, *a):
            return {"ok": False, "erro_codigo": "fora_fluxo", "erros": ["x"]}

    st = dict(estado or {})
    ag = AgenteEquipe(st, lambda *x: {"id": 1}, lambda p: next(saidas),
                      autonomia=Aut(), registrar_licao=lambda **k: reg)
    msgs = []
    ag._comentar = lambda m, cid=0: msgs.append(m)
    ag._ack = lambda cid=0: None
    ag._tarefa("prova item6", "Buffy", 1)
    return ag, msgs


def test_erro_do_cofre_nao_vaza_no_comentario_final():
    reg = {"ok": False, "erro": "falhou chave sk-ABC123 e senha=TOPSECRET"}
    _, msgs = _roda(reg)
    tudo = "\n".join(msgs)
    assert "sk-ABC123" not in tudo, msgs
    assert "TOPSECRET" not in tudo, msgs


def test_ultimo_erro_licao_nao_vaza_no_comentario_final():
    st = {"ultimo_erro_licao": "quebrou com token=SEGREDO123"}
    _, msgs = _roda(None, estado=st)
    tudo = "\n".join(msgs)
    assert "SEGREDO123" not in tudo, msgs
    assert "token=" not in tudo, msgs

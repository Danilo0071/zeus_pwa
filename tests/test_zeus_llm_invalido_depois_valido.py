"""Buffy 15/12 (Muse 7753259344): LLM invalido -> valido, com erro exato.

1) 1a resposta do LLM nao e JSON: o retry precisa carregar o tipo e a
   mensagem sanitizada da excecao no feedback; com a 2a resposta valida,
   a tarefa vira proposta (tarefa_pr).
2) 2 respostas invalidas: o comentario final mostra o erro exato.
"""
import json
import sys

sys.path.insert(0, "agentes")
import zeus_agente_equipe as eq


class Aut:
    def __init__(self):
        self.tentativas = []

    def propor(self, titulo, corpo, arquivos):
        self.tentativas.append(sorted(arquivos))
        return {"ok": True, "pr": 902, "branch": "buffy/prova-llm"}


def test_invalido_depois_valido_e_erro_exato_no_final():
    prompts = []

    def llm(prompt):
        prompts.append(prompt)
        if len(prompts) == 1:
            return "isto nao e json, tem token: ghp_abcdef123456"
        return json.dumps({"titulo": "t",
                           "arquivos": {"agentes/zeus_prova.py": "X = 1\n"}})

    aut = Aut()
    ag = eq.AgenteEquipe({}, lambda *a: {"id": 1}, llm, aut)
    r = ag._tarefa("**Muse:** Zeus, cria agentes/zeus_prova.py com X=1.",
                   "Muse", 31)
    assert r == "tarefa_pr", r
    assert len(prompts) == 2
    assert "JSONDecodeError" in prompts[1]
    assert "ghp_" not in prompts[1]

    comentarios = []

    def llm2(prompt):
        return "lixo { ainda quebrado"

    def _comentar(*a):
        if len(a) >= 3 and isinstance(a[2], dict):
            comentarios.append(a[2].get("body") or "")
        elif a:
            comentarios.append(str(a[0]))

    ag2 = eq.AgenteEquipe({}, _comentar, llm2, Aut())
    r2 = ag2._tarefa("**Muse:** Zeus, cria agentes/zeus_prova.py com X=1.",
                     "Muse", 32)
    assert r2 == "tarefa_invalida", r2
    assert comentarios and "JSONDecodeError" in comentarios[-1]


if __name__ == "__main__":
    test_invalido_depois_valido_e_erro_exato_no_final()
    print("llm-invalido ok")

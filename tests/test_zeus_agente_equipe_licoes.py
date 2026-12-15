"""Fatia 1b (Buffy 15/12): licoes em Neuralese ligadas no AgenteEquipe.

Sem injetado, o comportamento e o de antes; com injetado, a falha da
tarefa grava a licao UMA vez e o gerador le as licoes do tema.
"""
import json
import sys

sys.path.insert(0, "agentes")
import zeus_agente_equipe as eq


class FakeAut:
    def __init__(self, respostas):
        self.respostas = list(respostas)
        self.chamadas = []

    def propor(self, titulo, corpo, arquivos):
        self.chamadas.append((titulo, corpo, arquivos))
        return self.respostas.pop(0) if self.respostas else {"ok": False}


def _agente(respostas=None, registrar=None, contexto=None, prompts=None):
    aut = FakeAut(respostas if respostas is not None else [{"ok": False}])

    def llm(prompt):
        if prompts is not None:
            prompts.append(prompt)
        return json.dumps({"titulo": "t", "arquivos": {"tests/test_x.py": "x = 1\n"}})

    api = lambda *a: {"id": 1}
    return eq.AgenteEquipe({}, api, llm, aut, registrar_licao=registrar,
                           contexto_licoes=contexto)


def test_falha_registra_licao_uma_vez_com_prova():
    chamadas = []
    ag = _agente([{"ok": False, "erro_codigo": "fora_do_fluxo",
                   "erro": "fora do fluxo"}],
                 registrar=lambda **kw: chamadas.append(kw))
    r = ag._tarefa("**Muse:** Zeus, corrige agentes/x.py e integra.", "Muse", 7)
    assert r == "tarefa_erro"
    assert len(chamadas) == 1
    assert chamadas[0]["prova"]
    assert chamadas[0]["erro"]


def test_excecao_no_registrador_nao_muda_o_retorno():
    def explode(**kw):
        raise RuntimeError("cofre fora")

    ag = _agente([{"ok": False, "erro_codigo": "fora_do_fluxo",
                   "erro": "fora do fluxo"}], registrar=explode)
    r = ag._tarefa("**Muse:** Zeus, corrige agentes/x.py e integra.", "Muse", 8)
    assert r == "tarefa_erro"
    assert "RuntimeError" in ag.s.get("ultimo_erro_licao", "")


def test_gerar_arquivos_anexa_licoes_do_tema():
    prompts = []
    ag = _agente(contexto=lambda tema: "L=(erro->causa->regra->prova) " + tema,
                 prompts=prompts)
    ag._gerar_arquivos("Zeus, em agentes/zeus_licoes.py muda uma linha.")
    assert "LICOES DO TEMA (Neuralese):" in prompts[0]
    assert "agentes/zeus_licoes.py" in prompts[0]


def test_licoes_do_tema_tem_teto_1500():
    prompts = []
    ag = _agente(contexto=lambda tema: "x" * 5000, prompts=prompts)
    ag._gerar_arquivos("Zeus, em agentes/zeus_licoes.py muda uma linha.")
    assert prompts[0].count("x") <= 1600


def test_sem_leitor_o_prompt_nao_muda():
    prompts = []
    ag = _agente(prompts=prompts)
    ag._gerar_arquivos("Zeus, em agentes/zeus_licoes.py muda uma linha.")
    assert "LICOES DO TEMA (Neuralese):" not in prompts[0]

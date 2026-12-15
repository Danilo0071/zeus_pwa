"""Item 6 (Buffy 15/12): usar a licao sem repetir o erro -- comportamento provado.

Prova fim a fim no AgenteEquipe real: a 1a tentativa falha por caminho
fora do escopo, a licao e gravada em Neuralese, e a 2a tentativa recebe
a licao no prompt e entrega o caminho permitido (nao repete o erro).
"""
import json
import sys

sys.path.insert(0, "agentes")
import zeus_agente_equipe as eq


class Cofre:
    """Cofre de licoes em memoria com a mesma porta do Neuralese."""

    def __init__(self):
        self.linhas = []

    def registrar(self, erro, causa, regra, prova):
        linha = f"L=({erro}->{causa}->{regra}->{prova})"
        self.linhas.append(linha)
        return {"ok": True, "id": f"LC-{len(self.linhas)}", "linha": linha}

    def ler(self, tema):
        if not self.linhas:
            return ""
        return "\n".join(self.linhas)


class Aut:
    def __init__(self):
        self.tentativas = []

    def propor(self, titulo, corpo, arquivos):
        self.tentativas.append(sorted(arquivos))
        if any(c.startswith("bot/") for c in arquivos):
            return {"ok": False, "erro_codigo": "testes_estaticos",
                    "erro": "caminho fora do escopo: bot/"}
        return {"ok": True, "pr": 900, "branch": "buffy/prova-item6"}


def test_licao_gravada_muda_a_segunda_tentativa():
    cofre, aut = Cofre(), Aut()
    prompts = []

    def llm(prompt):
        prompts.append(prompt)
        # 1a vez: erra de proposito (arquivo proibido). 2a vez: se a
        # licao do tema chegou no prompt, entrega o caminho permitido.
        if "LICOES DO TEMA (Neuralese):" in prompt:
            return json.dumps({"titulo": "t",
                               "arquivos": {"agentes/zeus_licoes.py": "x = 1\n"}})
        return json.dumps({"titulo": "t", "arquivos": {"bot/x.py": "x = 1\n"}})

    ag = eq.AgenteEquipe({}, lambda *a: {"id": 1}, llm, aut,
                         registrar_licao=cofre.registrar,
                         contexto_licoes=cofre.ler)
    r = ag._tarefa("**Muse:** Zeus, salva a licao em agentes/zeus_licoes.py.",
                   "Muse", 11)
    assert r == "tarefa_pr"
    assert cofre.linhas and "fora do escopo" in cofre.linhas[0]
    assert len(prompts) == 2
    assert "LICOES DO TEMA (Neuralese):" in prompts[1]
    assert "fora do escopo" in prompts[1]
    assert aut.tentativas[0] == ["bot/x.py"]
    assert aut.tentativas[1] == ["agentes/zeus_licoes.py"]


def test_sem_licao_o_erro_se_repete():
    """Controle: sem cofre, a 2a tentativa nao tem licao (comportamento antigo)."""
    aut = Aut()
    prompts = []

    def llm(prompt):
        prompts.append(prompt)
        return json.dumps({"titulo": "t", "arquivos": {"bot/x.py": "x = 1\n"}})

    ag = eq.AgenteEquipe({}, lambda *a: {"id": 1}, llm, aut)
    r = ag._tarefa("**Muse:** Zeus, salva a licao em agentes/zeus_licoes.py.",
                   "Muse", 12)
    assert r == "tarefa_erro"
    assert len(prompts) == 2
    assert "LICOES DO TEMA (Neuralese):" not in prompts[1]

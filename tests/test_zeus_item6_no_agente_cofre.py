"""Item 6 (Buffy 15/12): prova no agente com o cofre REAL em memoria.

Usa zeus_neuralese_memoria (registrar_licao_equipe/contexto_licoes) e o
AgenteEquipe, com o mesmo contrato do bot: a 1a tentativa erra, a licao
vai para o cofre, e a 2a tentativa recebe a licao relida e acerta.
"""
import copy
import json
import sys

sys.path.insert(0, "agentes")
import zeus_agente_equipe as eq
import zeus_neuralese_memoria as mem


class CofreFalso:
    def __init__(self):
        self.objetos = {"memoria/outro.json": {"seed": True}}

    def baixar(self, chave):
        obj = self.objetos.get(chave)
        return copy.deepcopy(obj) if obj is not None else None

    def salvar(self, chave, obj):
        self.objetos[chave] = copy.deepcopy(obj)
        return True

    def listar(self, prefixo):
        return [{"fileName": c} for c in sorted(self.objetos)
                if c.startswith(prefixo)]


class EspelhoFalso:
    def __init__(self):
        self.objetos = {}

    def configurado(self, getenv=None):
        return True

    def baixar(self, chave, getenv=None):
        dados = self.objetos.get(chave)
        return ("ausente", None) if dados is None else ("ok", dados)

    def baixar_com_etag(self, chave, etag_conhecido=None, getenv=None):
        estado, dados = self.baixar(chave, getenv=getenv)
        if estado != "ok":
            return estado, None, None
        import hashlib
        return "ok", dados, "etag:" + hashlib.sha256(bytes(dados)).hexdigest()[:16]

    def espelhar_put_condicional(self, chave, dados, etag_esperado,
                                 ctype=None, getenv=None):
        import hashlib
        store = self.r2 if hasattr(self, "r2") else self.objetos
        atual = store.get(chave)
        etag_atual = (None if atual is None else
                      "etag:" + hashlib.sha256(bytes(atual)).hexdigest()[:16])
        if etag_atual != etag_esperado:
            return "conflito", None
        if not getattr(self, "r2_put_ok", True):
            return "falha", None
        store[chave] = bytes(dados)
        return "ok", "etag:" + hashlib.sha256(bytes(dados)).hexdigest()[:16]

    def espelhar_put(self, chave, dados, ctype=None, getenv=None):
        self.objetos[chave] = bytes(dados)
        return True


class Aut:
    def __init__(self):
        self.tentativas = []

    def propor(self, titulo, corpo, arquivos):
        self.tentativas.append(sorted(arquivos))
        if any(c.startswith("bot/") for c in arquivos):
            return {"ok": False, "erro_codigo": "testes_estaticos",
                    "erro": "caminho fora do escopo: bot/"}
        return {"ok": True, "pr": 901, "branch": "buffy/prova-item6"}


def test_agente_usa_cofre_real_e_nao_repete():
    cofre, espelho, aut = CofreFalso(), EspelhoFalso(), Aut()
    prompts = []

    def llm(prompt):
        prompts.append(prompt)
        if "LICOES DO TEMA (Neuralese):" in prompt:
            return json.dumps({"titulo": "t",
                               "arquivos": {"agentes/zeus_licoes.py": "x = 1\n"}})
        return json.dumps({"titulo": "t", "arquivos": {"bot/x.py": "x = 1\n"}})

    ag = eq.AgenteEquipe(
        {}, lambda *a: {"id": 1}, llm, aut,
        registrar_licao=lambda erro, causa, regra, prova:
            mem.registrar_licao_equipe(cofre.baixar, cofre.salvar, erro,
                                       causa, regra, b2_listar=cofre.listar,
                                       espelho=espelho),
        contexto_licoes=lambda tema: "\n".join(
            mem.contexto_licoes(cofre.baixar, cofre.salvar, tema,
                                b2_listar=cofre.listar, espelho=espelho) or []))
    r = ag._tarefa("**Muse:** Zeus, salva a licao em agentes/zeus_licoes.py.",
                   "Muse", 21)
    assert r == "tarefa_pr"
    assert len(prompts) == 2
    assert "LICOES DO TEMA (Neuralese):" in prompts[1]
    assert "L=(" in prompts[1]
    gravadas = [c for c in cofre.objetos if c.startswith("memoria/licoes")]
    assert gravadas, "nada no cofre"
    assert aut.tentativas[0] == ["bot/x.py"]
    assert aut.tentativas[1] == ["agentes/zeus_licoes.py"]
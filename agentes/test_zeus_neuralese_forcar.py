# -*- coding: utf-8 -*-
"""Testes da avaliação Neuralese forçada no código (Danilo 18:39).

Mock fiel ao contrato do bot (baixar ausente=None, salvar
True/False, listar fileName) + espelho R2 mesma assinatura.
Avaliação: buscar LC-...F226 -> registrar nova -> reler mesma
linha. Guarda AST: local/uuid/handler esvaziado reprova;
menção em docstring e memoria/licoes.json (chave real) passa.
"""
import copy
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from zeus_neuralese_forcar import (  # noqa: E402
    ID_ORIGEM, avaliar_proposta, executar_avaliacao,
    instalar_tick_neuralese)

ORIGEM = {"id": ID_ORIGEM, "problema": "persistencia",
          "causa_raiz": "handler_sem_chamador",
          "solucao_aplicada": "L=(persistencia→handler_sem_"
                              "chamador→gatilho_runtime→prova)",
          "regra_preventiva": "gatilho_runtime",
          "origem": "equipe-zeus", "resultado": "aplicada"}


class CofreFalso:
    def __init__(self, com_origem=True, falhar_salvar=False):
        self.objetos = {"memoria/outro.json": {"seed": True}}
        if com_origem:
            self.objetos["memoria/licoes.json"] = [dict(ORIGEM)]
        self.falhar_salvar = falhar_salvar

    def baixar(self, chave):
        obj = self.objetos.get(chave)
        return copy.deepcopy(obj) if obj is not None else None

    def salvar(self, chave, obj):
        if self.falhar_salvar:
            return False
        self.objetos[chave] = copy.deepcopy(obj)
        return True

    def listar(self, prefixo):
        return [{"fileName": c} for c in sorted(self.objetos)
                if c.startswith(prefixo)]


class EspelhoFalso:
    def __init__(self, com_origem=True):
        self.objetos = {}
        if com_origem:
            self.objetos["memoria/licoes.json"] = json.dumps(
                [ORIGEM]).encode("utf-8")

    def configurado(self, getenv=None):
        return True

    def baixar(self, chave, getenv=None):
        dados = self.objetos.get(chave)
        return ("ausente", None) if dados is None else ("ok", dados)

    def espelhar_put(self, chave, dados, ctype=None, getenv=None):
        self.objetos[chave] = bytes(dados)
        return True


def _avaliar(cofre, espelho, relatos):
    return executar_avaliacao(
        cofre.baixar, cofre.salvar, cofre.listar,
        espelho=espelho, reportar=relatos.append)


def test_avaliacao_completa_ok_com_tres_provas():
    cofre, espelho, relatos = CofreFalso(), EspelhoFalso(), []
    r = _avaliar(cofre, espelho, relatos)
    assert r["ok"] is True and r["passo"] == "conferir"
    assert ID_ORIGEM in r["origem"]
    assert r["nova"] == r["relida"]
    assert "persistencia_local_repetida" in r["nova"]
    assert relatos and "ok=True" in relatos[0]
    # Nova lição ficou na memória real, não em arquivo local.
    ids = [l["id"] for l in cofre.objetos["memoria/licoes.json"]]
    assert ID_ORIGEM in ids and len(ids) == 2


def test_sem_origem_falha_no_primeiro_passo():
    cofre = CofreFalso(com_origem=False)
    espelho, relatos = EspelhoFalso(com_origem=False), []
    r = _avaliar(cofre, espelho, relatos)
    assert r["ok"] is False and r["passo"] == "buscar_origem"
    assert "ok=False" in relatos[0]


def test_gravacao_falhando_ok_false_sem_inventar():
    cofre = CofreFalso(falhar_salvar=True)
    r = _avaliar(cofre, EspelhoFalso(), [])
    assert r["ok"] is False and r["nova"] is None


def test_tick_sem_arma_nao_toca_cofre():
    cofre, espelho = CofreFalso(), EspelhoFalso()
    tick = instalar_tick_neuralese(
        cofre.baixar, cofre.salvar, cofre.listar,
        getenv=lambda _v: None, espelho=espelho)
    assert tick() is None and tick("outra coisa") is None
    assert len(cofre.objetos["memoria/licoes.json"]) == 1


def test_tick_comando_e_ambiente_uma_vez_so():
    for kwargs in ({"texto": "avaliar neuralese agora"},
                   {"texto": None}):
        cofre, espelho = CofreFalso(), EspelhoFalso()
        getenv = (lambda _v: "1") if kwargs["texto"] is None \
            else (lambda _v: None)
        tick = instalar_tick_neuralese(
            cofre.baixar, cofre.salvar, cofre.listar,
            getenv=getenv, espelho=espelho)
        r = tick(kwargs["texto"])
        assert r["ok"] is True
        assert tick(kwargs["texto"]) is None  # 1x por processo


def test_guarda_rejeita_local_uuid_e_handler_trocado():
    proposta = {
        "agentes/storage.py":
            "import json, uuid\n"
            "def registrar_licao_real(texto, fonte):\n"
            "    json.dump([], open('agentes/_licoes.json','w'))\n"
            "    return {'ok': True, 'id': str(uuid.uuid4())}\n",
        "agentes/zeus_handler_persistencia.py":
            "def handler_registrar_licao(texto, fonte):\n"
            "    return {'ok': True}\n",
    }
    r = avaliar_proposta(proposta)
    assert r["ok"] is False and len(r["erros"]) >= 3, r


def test_guarda_aceita_caminho_real_e_mencao():
    proposta = {
        "agentes/ok.py":
            '"""Nunca gravar em _licoes.json local."""\n'
            "CHAVE = 'memoria/licoes.json'\n"
            "def f(handler):\n"
            "    return handler\n",
    }
    assert avaliar_proposta(proposta) == {"ok": True, "erros": []}


def test_guarda_handler_real_intacto_passa():
    linhas = ["# linha %d" % i for i in range(120)]
    conteudo = "\n".join(linhas) + (
        "\ndef handler_registrar_licao(b2_baixar, b2_salvar, "
        "b2_listar=None):\n    return {'ok': False}\n")
    r = avaliar_proposta(
        {"agentes/zeus_handler_persistencia.py": conteudo})
    assert r["ok"] is True, r


if __name__ == "__main__":
    testes = [(n, f) for n, f in sorted(globals().items())
              if n.startswith("test_") and callable(f)]
    falhas = 0
    for nome, fn in testes:
        try:
            fn()
            print("PASS", nome)
        except Exception as exc:
            falhas += 1
            print("FAIL", nome, "-", exc)
    print("%d/%d PASS" % (len(testes) - falhas, len(testes)))
    sys.exit(1 if falhas else 0)

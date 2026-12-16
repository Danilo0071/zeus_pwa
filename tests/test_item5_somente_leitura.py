# -*- coding: utf-8 -*-
import json, os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from agentes.zeus_neuralese_memoria import verificar_licao_somente_leitura
from agentes.zeus_agente_equipe import AgenteEquipe

EC72 = "LC-20261216-000309-EC72"
OUTRA = "LC-20261215-232248-8A7A"
LICOES = [
    {"id": OUTRA, "problema": "outra", "causa_raiz": "x",
     "regra_preventiva": "y", "solucao_aplicada": "z"},
    {"id": EC72, "problema": "canario_persistencia_item_5_limpo",
     "causa_raiz": "campos_separados_apos_correcao",
     "regra_preventiva": "confirmar_erro_causa_regra_sem_mistura",
     "solucao_aplicada": "L=(...)"},
]
BRUTO = json.dumps(LICOES).encode()

class Espelho:
    def configurado(self, getenv=None):
        return True
    def baixar(self, chave, getenv=None):
        assert chave == "memoria/licoes.json"
        return "ok", BRUTO
    def espelhar_put(self, *a, **k):
        raise AssertionError("gravou no R2")

def baixar(chave):
    assert chave == "memoria/licoes.json"
    return {"licoes": LICOES}

def test_verificacao_sem_gravar():
    r = verificar_licao_somente_leitura(
        baixar, EC72, espelho=Espelho(), ids_conhecidos=[OUTRA])
    assert r["ok"] and r["fonte_alvo"] == "r2", r
    assert r["gravacoes_tentadas"] == 0
    assert r["fontes"]["r2"]["total"] == 2
    assert r["fontes"]["b2"]["ids_conhecidos_presentes"] == [OUTRA]
    assert r["divergencia_r2_b2"] == {"so_r2": [], "so_b2": []}
    assert r["campos_alvo"]["erro"].startswith("canario")

def test_alvo_ausente_falha():
    r = verificar_licao_somente_leitura(
        baixar, "LC-20261216-000000-FFFF", espelho=Espelho())
    assert not r["ok"] and r["gravacoes_tentadas"] == 0

def test_rota_equipe_nao_grava():
    msgs = []
    class Aut:
        def verificar_licao_somente_leitura(self, alvo, conhecidos):
            assert alvo == EC72 and conhecidos == [OUTRA]
            return {"ok": True, "fonte_alvo": "r2",
                    "gravacoes_tentadas": 0,
                    "campos_alvo": {"erro": "a", "causa": "b", "regra": "c"},
                    "fontes": {}, "divergencia_r2_b2": None}
        def registrar_e_reler_licao(self, *a):
            raise AssertionError("rota de gravacao chamada")
    ag = AgenteEquipe({}, lambda m, c, p: msgs.append(p) or {},
                      lambda prompt: "{}", autonomia=Aut())
    corpo = ("Zeus, verificacao somente leitura da licao %s, sem gravar, "
             "sem PR novo, conferir tambem %s" % (EC72, OUTRA))
    assert ag._processar(corpo, "Toqi", 1) == "verificacao_licao"
    assert "SOMENTE LEITURA" in str(msgs)

if __name__ == "__main__":
    test_verificacao_sem_gravar(); test_alvo_ausente_falha()
    test_rota_equipe_nao_grava(); print("3/3 PASS")

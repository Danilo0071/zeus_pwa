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
    assert r["ok"] and r["ok_ambas_fontes"] and r["ok_alguma_fonte"], r
    assert r["campos_iguais_r2_b2"] is True and r["erro"] is None
    assert r["gravacoes_tentadas"] == 0
    assert r["fontes"]["r2"]["total"] == 2
    assert r["fontes"]["b2"]["ids_conhecidos_presentes"] == [OUTRA]
    assert r["divergencia_r2_b2"] == {"so_r2": [], "so_b2": []}
    resumo = r["campos_alvo_resumo"]["r2"]["erro"]
    assert resumo["presente"] and resumo["hash"] and resumo["tamanho"] > 0
    assert "canario" not in repr(r)  # campo bruto nunca sai

def test_alvo_ausente_falha():
    r = verificar_licao_somente_leitura(
        baixar, "LC-20261216-000000-FFFF", espelho=Espelho())
    assert not r["ok"] and r["gravacoes_tentadas"] == 0

def test_rota_equipe_nao_grava():
    msgs = []
    class Aut:
        def verificar_licao_somente_leitura(self, alvo, conhecidos):
            assert alvo == EC72 and conhecidos == [OUTRA]
            return {"ok": True, "ok_alguma_fonte": True,
                    "ok_ambas_fontes": True, "campos_iguais_r2_b2": True,
                    "gravacoes_tentadas": 0, "erro": None,
                    "campos_alvo_resumo": {"r2": {"erro": {
                        "presente": True, "tamanho": 3, "hash": "abc"}}},
                    "fontes": {}, "divergencia_r2_b2": None}
        def registrar_e_reler_licao(self, *a):
            raise AssertionError("rota de gravacao chamada")
    ag = AgenteEquipe({}, lambda m, c, p: msgs.append(p) or {},
                      lambda prompt: "{}", autonomia=Aut())
    corpo = ("Zeus, verificacao somente leitura da licao %s, sem gravar, "
             "sem PR novo, conferir tambem %s" % (EC72, OUTRA))
    assert ag._processar(corpo, "Toqi", 1) == "verificacao_licao"
    assert "SOMENTE LEITURA" in str(msgs)

# --- Negativos da revisao Toqi 15/12 21:45 ---
SEGREDO = "SEGREDO_TESTE_NAO_PODE_SAIR"

def _licoes_com_segredo(regra=SEGREDO):
    return [{"id": EC72, "problema": SEGREDO, "causa_raiz": SEGREDO,
             "regra_preventiva": regra}]

class EspelhoSegredo(Espelho):
    def baixar(self, chave, getenv=None):
        return "ok", json.dumps(_licoes_com_segredo()).encode()

def test_saida_sem_conteudo_privado():
    r = verificar_licao_somente_leitura(
        lambda c: {"licoes": _licoes_com_segredo()}, EC72,
        espelho=EspelhoSegredo())
    assert r["ok"], r
    assert SEGREDO not in repr(r)

class EspelhoFora(Espelho):
    def baixar(self, chave, getenv=None):
        return "erro", None

def test_fonte_indisponivel_nao_vira_ok():
    r = verificar_licao_somente_leitura(baixar, EC72, espelho=EspelhoFora())
    assert not r["ok"] and not r["ok_ambas_fontes"], r
    assert r["ok_alguma_fonte"] is True  # parcial rotulado, nao ok
    assert r["erro"] == "fonte_indisponivel:r2", r
    assert r["campos_iguais_r2_b2"] is None

def test_divergencia_campos_nao_vira_ok():
    def baixar_divergente(chave):
        return {"licoes": _licoes_com_segredo(regra="outra_regra")}
    r = verificar_licao_somente_leitura(
        baixar_divergente, EC72, espelho=EspelhoSegredo())
    assert not r["ok"] and r["campos_iguais_r2_b2"] is False, r
    assert r["erro"] == "divergencia_campos_r2_b2", r
    assert SEGREDO not in repr(r)

if __name__ == "__main__":
    test_verificacao_sem_gravar(); test_alvo_ausente_falha()
    test_rota_equipe_nao_grava(); test_saida_sem_conteudo_privado()
    test_fonte_indisponivel_nao_vira_ok()
    test_divergencia_campos_nao_vira_ok(); print("6/6 PASS")

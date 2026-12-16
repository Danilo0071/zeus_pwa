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
    assert resumo["presente"] and resumo["tamanho"] > 0
    assert set(resumo) == {"presente", "tamanho"}  # sem hash (Toqi #396)
    assert "hash" not in repr(r)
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
                        "presente": True, "tamanho": 98765}}},
                    "fontes": {"r2": {"total": 54321,
                        "ids_conhecidos_presentes": [OUTRA],
                        "duplicados": [EC72]}},
                    "divergencia_r2_b2": {"so_r2": [OUTRA]},
                    "por_id": [
                        {"id": EC72, "ok": True, "fonte": "r2+b2"},
                        {"id": OUTRA, "ok": True, "fonte": "r2+b2"},
                        {"id": "LC-20261216-000000-FFFF", "ok": True,
                         "fonte": "r2+b2"}]}
        def registrar_e_reler_licao(self, *a):
            raise AssertionError("rota de gravacao chamada")
    ag = AgenteEquipe({}, lambda m, c, p: msgs.append(p) or {},
                      lambda prompt: "{}", autonomia=Aut())
    corpo = ("Zeus, verificacao somente leitura da licao %s, sem gravar, "
             "sem PR novo, conferir tambem %s" % (EC72, OUTRA))
    assert ag._processar(corpo, "Toqi", 1) == "verificacao_licao"
    texto = msgs[-1]["body"] if isinstance(msgs[-1], dict) \
        else str(msgs[-1])
    assert ("Verificacao SOMENTE LEITURA: ok_ambas_fontes=True "
            "campos_iguais_r2_b2=True gravacoes_tentadas=0 "
            "erro=None") in texto, texto
    assert "ok=True fonte=r2+b2 id=%s" % EC72 in texto, texto
    assert "ok=True fonte=r2+b2 id=%s" % OUTRA in texto, texto
    assert "FFFF" not in texto, texto  # id nao pedido descartado
    for vazamento in ("98765", "54321", "tamanho",
                      "total", "ok_alguma_fonte", "presente",
                      "duplicados", "divergencia"):
        assert vazamento not in texto, (vazamento, texto)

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

# --- Negativos da revisao Toqi PR #396: sem hash, erro generico ---
import hashlib as _hl

def test_sem_hashes_expostos():
    r = verificar_licao_somente_leitura(
        lambda c: {"licoes": _licoes_com_segredo()}, EC72,
        espelho=EspelhoSegredo())
    assert r["ok"] and r["campos_iguais_r2_b2"] is True, r
    assert "hash" not in repr(r)
    assert _hl.sha256(SEGREDO.encode()).hexdigest()[:16] not in repr(r)
    assert SEGREDO not in repr(r)

def test_igualdade_valores_normalizados_em_memoria():
    # Tamanhos diferentes, mesmo valor normalizado -> iguais.
    r2 = [{"id": EC72, "problema": "  erro   x ", "causa_raiz": "causa\ny",
           "regra_preventiva": "regra z"}]
    b2 = [{"id": EC72, "problema": "erro x", "causa_raiz": "causa y",
           "regra_preventiva": "regra z"}]
    class Esp(Espelho):
        def baixar(self, chave, getenv=None):
            return "ok", json.dumps(r2).encode()
    r = verificar_licao_somente_leitura(
        lambda c: {"licoes": b2}, EC72, espelho=Esp())
    assert r["ok"] and r["campos_iguais_r2_b2"] is True, r
    # Mesmo tamanho, conteudo diferente -> divergencia (nao compara
    # resumo/tamanho, compara o valor em memoria).
    b2[0]["regra_preventiva"] = "regra w"
    r = verificar_licao_somente_leitura(
        lambda c: {"licoes": b2}, EC72, espelho=Esp())
    assert not r["ok"] and r["campos_iguais_r2_b2"] is False, r
    assert r["erro"] == "divergencia_campos_r2_b2", r

def test_excecao_leitura_b2_sentinela_nao_sai():
    def baixar_quebra(chave):
        raise RuntimeError(SEGREDO)
    r = verificar_licao_somente_leitura(
        baixar_quebra, EC72, espelho=EspelhoSegredo())
    assert not r["ok"] and r["erro"] == "fonte_indisponivel:b2", r
    assert r["fontes"]["b2"]["erro"] == "leitura_falhou", r
    assert SEGREDO not in repr(r)

def test_erro_leitura_r2_sentinela_nao_sai():
    class Esp(Espelho):
        def baixar(self, chave, getenv=None):
            return SEGREDO, None  # estado vira texto da excecao
    r = verificar_licao_somente_leitura(baixar, EC72, espelho=Esp())
    assert not r["ok"] and r["erro"] == "fonte_indisponivel:r2", r
    assert r["fontes"]["r2"]["erro"] == "leitura_falhou", r
    assert SEGREDO not in repr(r)
    class EspQuebra(Espelho):
        def baixar(self, chave, getenv=None):
            raise RuntimeError(SEGREDO)
    r = verificar_licao_somente_leitura(baixar, EC72, espelho=EspQuebra())
    assert not r["ok"] and r["fontes"]["r2"]["erro"] == "leitura_falhou", r
    assert SEGREDO not in repr(r)

def test_conteudo_ilegivel_sentinela_nao_sai():
    r = verificar_licao_somente_leitura(
        lambda c: SEGREDO.encode(), EC72, espelho=EspelhoSegredo())
    assert not r["ok"] and r["fontes"]["b2"]["erro"] == "ilegivel", r
    assert SEGREDO not in repr(r)

def _agente_com_aut(aut, msgs):
    ag = AgenteEquipe({}, lambda m, c, p: msgs.append(p) or {},
                      lambda prompt: "{}", autonomia=aut)
    corpo = ("Zeus, verificacao somente leitura da licao %s, sem gravar, "
             "sem PR novo" % EC72)
    return ag._processar(corpo, "Toqi", 1)

def test_excecao_handler_sentinela_nao_vai_comentario():
    class Aut:
        def verificar_licao_somente_leitura(self, alvo, conhecidos):
            raise RuntimeError(SEGREDO)
    msgs = []
    assert _agente_com_aut(Aut(), msgs) == "verificacao_licao_erro"
    assert SEGREDO not in str(msgs)
    assert "erro=verificacao_falhou" in str(msgs)

def test_retorno_handler_sentinela_nao_vai_comentario():
    class Aut:
        def verificar_licao_somente_leitura(self, alvo, conhecidos):
            return {"ok": False, "erro": SEGREDO,
                    "campos_alvo_resumo": {"r2": {"erro": {
                        "presente": True, "tamanho": 3,
                        "hash": SEGREDO}}},
                    "fontes": {"r2": {"erro": SEGREDO,
                                      "duplicados": [SEGREDO]}},
                    "divergencia_r2_b2": {"so_r2": [SEGREDO],
                                          "so_b2": []}}
    msgs = []
    assert _agente_com_aut(Aut(), msgs) == "verificacao_licao_erro"
    assert SEGREDO not in str(msgs)
    assert "erro=erro_generico" in str(msgs)
    assert "hash" not in str(msgs)

def test_falha_licao_uma_vez_sanitizada():
    # #393 comenta a falha na hora; o final nao duplica via
    # _falha_licao nem vaza erro/fonte/id crus.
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
    reg = {"ok": False, "fonte": "evil", "id": "x",
           "erro": "cofre fora token=nao-vaza"}
    ag = AgenteEquipe({}, lambda *x: {"id": 1}, lambda p: next(saidas),
                      autonomia=Aut(), registrar_licao=lambda **k: reg)
    msgs = []
    ag._comentar = lambda m, cid=0: msgs.append(m)
    ag._ack = lambda cid=0: None
    assert ag._tarefa("prova item6", "Buffy", 1) == "tarefa_pr", msgs
    falha = [m for m in msgs if "Licao nao gravada no cofre" in m]
    assert len(falha) == 1 and "ok=False" in falha[0], msgs
    assert "nao-vaza" not in " ".join(msgs)
    assert "NAO provada" not in msgs[-1] and "evil" not in msgs[-1]

# --- Veneno r2_put + sentinela (auditoria 16/12, PR #396) ---
def test_espelho_escrita_via_proxy_e_veneno():
    from agentes.zeus_neuralese_memoria import _EspelhoSomenteLeitura
    gravou = []
    class EspGravador(Espelho):
        def espelhar_put(self, *a, **k):
            gravou.append(a); return True
        def espelhar_delete(self, *a, **k):
            gravou.append(a); return True
    tentativas = []
    def veneno(*a, **k):
        tentativas.append(1); raise RuntimeError("proibido")
    proxy = _EspelhoSomenteLeitura(EspGravador(), veneno)
    assert proxy.configurado() is True
    assert proxy.baixar("memoria/licoes.json")[0] == "ok"
    for nome in ("espelhar_put", "espelhar_delete", "put", "delete"):
        try:
            getattr(proxy, nome)("memoria/licoes.json", b"x")
            raise AssertionError(nome + " nao caiu no veneno")
        except RuntimeError:
            pass
    assert gravou == [] and len(tentativas) == 4

def test_verificacao_nunca_chama_espelhar_put():
    chamadas = []
    class EspSentinela(Espelho):
        def espelhar_put(self, *a, **k):
            chamadas.append(a); return True
    r = verificar_licao_somente_leitura(
        baixar, EC72, espelho=EspSentinela(), ids_conhecidos=[OUTRA])
    assert r["ok"] and r["gravacoes_tentadas"] == 0, r
    assert chamadas == []  # r2_put real nao existe no dict

if __name__ == "__main__":
    test_verificacao_sem_gravar(); test_alvo_ausente_falha()
    test_rota_equipe_nao_grava(); test_saida_sem_conteudo_privado()
    test_fonte_indisponivel_nao_vira_ok()
    test_divergencia_campos_nao_vira_ok(); test_sem_hashes_expostos()
    test_igualdade_valores_normalizados_em_memoria()
    test_excecao_leitura_b2_sentinela_nao_sai()
    test_erro_leitura_r2_sentinela_nao_sai()
    test_conteudo_ilegivel_sentinela_nao_sai()
    test_excecao_handler_sentinela_nao_vai_comentario()
    test_retorno_handler_sentinela_nao_vai_comentario()
    test_falha_licao_uma_vez_sanitizada()
    test_espelho_escrita_via_proxy_e_veneno()
    test_verificacao_nunca_chama_espelhar_put(); print("16/16 PASS")




# --- Por-id sanitizado (item 5, Muse 16/12) ---
SEIS = [EC72, OUTRA, "LC-20261215-160737-529B",
        "LC-20261215-151230-9E3D", "LC-20261214-214905-F822",
        "LC-20261214-195050-F226"]

def test_por_id_seis_licoes():
    licoes = [{"id": i, "problema": "p", "causa_raiz": "c",
               "regra_preventiva": "r"} for i in SEIS]
    class Esp(Espelho):
        def baixar(self, chave, getenv=None):
            return "ok", json.dumps(licoes).encode()
    r = verificar_licao_somente_leitura(
        lambda c: {"licoes": licoes}, EC72, espelho=Esp(),
        ids_conhecidos=SEIS[1:])
    assert r["ok"] and r["gravacoes_tentadas"] == 0, r
    assert r["por_id"] == [{"id": i, "ok": True, "fonte": "r2+b2"}
                           for i in SEIS], r["por_id"]

def test_por_id_ausente_e_divergente():
    so_r2 = [{"id": EC72, "problema": "p", "causa_raiz": "c",
              "regra_preventiva": "r"}]
    class Esp(Espelho):
        def baixar(self, chave, getenv=None):
            return "ok", json.dumps(so_r2).encode()
    r = verificar_licao_somente_leitura(
        lambda c: {"licoes": []}, EC72, espelho=Esp(),
        ids_conhecidos=[OUTRA])
    assert r["por_id"] == [
        {"id": EC72, "ok": False, "fonte": "r2"},
        {"id": OUTRA, "ok": False, "fonte": "nenhuma"}], r["por_id"]
    assert not r["ok"] and r["gravacoes_tentadas"] == 0

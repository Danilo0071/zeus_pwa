"""Etapa 1 do checklist: memoria do Zeus em Neuralese (fatia 1a).

Cofre falso com o contrato real do bot: b2_baixar ausente = None,
b2_salvar devolve True/False, b2_listar devolve dicts com fileName.
Espelho R2 falso com a assinatura de zeus_r2_espelho.
Nada de arquivo local, nada de id inventado.
"""
import copy
import sys

sys.path.insert(0, "agentes")
import zeus_neuralese as nl
import zeus_neuralese_memoria as mem
import zeus_licoes as zl


class CofreFalso:
    def __init__(self, falhar_salvar=False):
        self.objetos = {"memoria/outro.json": {"seed": True}}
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
    def __init__(self):
        self.objetos = {}

    def configurado(self, getenv=None):
        return True

    def baixar(self, chave, getenv=None):
        dados = self.objetos.get(chave)
        if dados is None:
            return ("ausente", None)
        return ("ok", dados)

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


def _reg(cofre, espelho, erro="encolhimento_apagou_arquivo",
         causa="gerador_sem_base", regra="ler_base_antes_de_propor"):
    return mem.registrar_licao_equipe(
        cofre.baixar, cofre.salvar, erro, causa, regra,
        b2_listar=cofre.listar, espelho=espelho)


def test_registrar_grava_rele_e_monta_linha():
    cofre, espelho = CofreFalso(), EspelhoFalso()
    r = _reg(cofre, espelho)
    assert r["ok"] is True and r["duplicada"] is False
    assert r["id"].startswith("LC-") and r["fonte"] in ("r2", "b2")
    d = nl.decodificar(r["neuralese"])
    assert d["erro"] == "encolhimento_apagou_arquivo"
    assert d["prova"] == "ok=True fonte=%s id=%s" % (r["fonte"], r["id"])


def test_mesma_licao_nao_grava_duas_vezes():
    cofre, espelho = CofreFalso(), EspelhoFalso()
    r1 = _reg(cofre, espelho)
    r2 = _reg(cofre, espelho)
    assert r1["ok"] and r2["ok"] and r2["duplicada"] is True
    assert r2["id"] == r1["id"]
    assert r2["neuralese"] == r1["neuralese"]
    gravadas = [l for l in cofre.baixar("memoria/licoes.json") or []
                if isinstance(l, dict)]
    assert len(gravadas) == 1


def test_texto_apenas_normalizado_diferente_nao_e_dedupe_exato():
    cofre, espelho = CofreFalso(), EspelhoFalso()
    r1 = _reg(cofre, espelho, erro="Ação apagada", causa="Sem base")
    r2 = _reg(cofre, espelho, erro="acao apagada", causa="sem BASE")
    assert r1["ok"] and r2["ok"]
    assert r2["duplicada"] is False and r2["id"] != r1["id"]
    assert mem.chave_licao("Ação apagada", "Sem base") != \
        mem.chave_licao("acao apagada", "sem BASE")
    assert nl.decodificar(r1["neuralese"])["erro"] == "Ação apagada"
    assert nl.decodificar(r2["neuralese"])["erro"] == "acao apagada"


def test_campos_grandes_sao_compactados_no_limite():
    cofre, espelho = CofreFalso(), EspelhoFalso()
    erro = "erro " + "x" * 500
    causa = "causa " + "y" * 500
    regra = "regra " + "z" * 500
    r = mem.registrar_licao_equipe(
        cofre.baixar, cofre.salvar, erro, causa, regra,
        b2_listar=cofre.listar, espelho=espelho)
    assert r["ok"] is True
    d = nl.decodificar(r["neuralese"])
    for campo in ("erro", "causa", "regra"):
        assert len(d[campo]) <= mem.LIMITE_CAMPO
    assert len(r["neuralese"]) < 700
    licao = cofre.baixar("memoria/licoes.json")[0]
    assert len(licao["problema"]) <= mem.LIMITE_CAMPO
    assert len(licao["causa_raiz"]) <= mem.LIMITE_CAMPO
    assert len(licao["regra_preventiva"]) <= mem.LIMITE_CAMPO


def test_campo_vazio_falha_sem_gravar():
    cofre, espelho = CofreFalso(), EspelhoFalso()
    for args in [("", "c", "r"), ("e", "  ", "r"), ("e", "c", "")]:
        r = mem.registrar_licao_equipe(
            cofre.baixar, cofre.salvar, *args,
            b2_listar=cofre.listar, espelho=espelho)
        assert r["ok"] is False and r["id"] is None
        assert r["neuralese"] is None
    assert cofre.baixar("memoria/licoes.json") is None


def test_sem_funcoes_do_bot_falha_fechado():
    r = mem.registrar_licao_equipe(None, None, "e", "c", "r")
    assert r["ok"] is False and r["neuralese"] is None


def test_salvar_falhando_e_ok_false_sem_id():
    cofre = CofreFalso(falhar_salvar=True)
    r = _reg(cofre, EspelhoFalso())
    assert r["ok"] is False and r["neuralese"] is None


def test_contexto_licoes_devolve_linha_neuralese_do_tema():
    cofre, espelho = CofreFalso(), EspelhoFalso()
    r = _reg(cofre, espelho, erro="encolhimento apagou arquivo",
             causa="gerador sem base", regra="ler a base antes de propor")
    linhas = mem.contexto_licoes(
        cofre.baixar, cofre.salvar, "encolhimento arquivo",
        b2_listar=cofre.listar, espelho=espelho, n=3)
    assert len(linhas) == 1
    d = nl.decodificar(linhas[0])
    assert d["erro"] == "encolhimento apagou arquivo"
    assert d["prova"] == "ok=True fonte=%s id=%s" % (r["fonte"], r["id"])


def test_contexto_tema_sem_relacao_e_vazio():
    cofre, espelho = CofreFalso(), EspelhoFalso()
    _reg(cofre, espelho)
    assert mem.contexto_licoes(
        cofre.baixar, cofre.salvar, "cotacao do dolar hoje",
        b2_listar=cofre.listar, espelho=espelho) == []


def test_contexto_sem_funcoes_e_vazio():
    assert mem.contexto_licoes(None, None, "licao") == []


def test_licoes_aproximadas_preservam_textos_e_prova_exata():
    # Regressao do PR #370: problema/causa parecidos, mas nao identicos,
    # precisam ocupar IDs distintos para a releitura provar o texto pedido.
    cofre, espelho = CofreFalso(), EspelhoFalso()
    causa = "merge_sem_registrar_reler_licao_no_cofre"
    regra = "merge_so_com_prova_ok_fonte_id_registrada_pelo_codigo"
    erro1 = "missao_sem_prova_pr355_rota_persistencia_licao_sem_pr_novo"
    erro2 = "missao_sem_prova_pr363_rota_persistencia_licao_store_local"
    assert zl._similaridade(erro1 + " " + causa,
                            erro2 + " " + causa) >= zl.LIMIAR_DUPLICADO
    r1 = _reg(cofre, espelho, erro=erro1, causa=causa, regra=regra)
    assert r1["ok"] is True
    r2 = _reg(cofre, espelho, erro=erro2, causa=causa, regra=regra)
    assert r2["ok"] is True, r2
    assert r2["id"] != r1["id"]
    assert r2["duplicada"] is False
    gravadas = cofre.baixar("memoria/licoes.json")
    assert len(gravadas) == 2
    assert [(l["problema"], l["causa_raiz"]) for l in gravadas] == [
        (erro1, causa), (erro2, causa)]
    assert nl.decodificar(r1["neuralese"])["erro"] == erro1
    assert nl.decodificar(r2["neuralese"])["erro"] == erro2
    # Repetir o pedido exato continua idempotente e retorna a mesma identidade.
    r3 = _reg(cofre, espelho, erro=erro2, causa=causa, regra=regra)
    assert r3["ok"] and r3["duplicada"] is True and r3["id"] == r2["id"]
    assert len(cofre.baixar("memoria/licoes.json")) == 2
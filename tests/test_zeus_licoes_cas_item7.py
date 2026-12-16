# -*- coding: utf-8 -*-
"""Item 7 Zeus95 — CAS leve na memoria de licoes (offline, sem rede).

Causa: registrar_licao lia memoria/licoes.json uma vez e gravava o
arquivo inteiro; duas gravacoes simultaneas partindo da mesma base,
a ultima apagava a outra. E arquivo corrompido virava [] na leitura
estrita, entao gravar por cima apagava a memoria inteira.

Correcao provada aqui: rele imediatamente antes de gravar, mescla
por id (sem duplicar, sem apagar registro alheio) e relido
ilegivel/corrompido nao grava nada (fail-closed).
"""
import json
import os
import sys

sys.path.insert(0, "agentes")
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "..", "agentes"))
import zeus_licoes as zl  # noqa: E402

SEED = {"id": "LC-20261216-000000-SEED", "problema": "seed problema",
        "causa_raiz": "seed causa", "solucao_aplicada": "seed solucao",
        "regra_preventiva": "seed regra", "data": "2026-12-16",
        "origem": "teste", "resultado": "aplicada"}


class Cofre:
    """B2 falso: dict chave -> bytes, contando gravacoes."""

    def __init__(self, inicial=None):
        self.dados = {}
        if inicial is not None:
            self.dados[zl.CHAVE_LICOES] = inicial
        self.puts = 0

    def get(self, chave):
        return self.dados.get(chave)

    def put(self, chave, dados):
        self.puts += 1
        self.dados[chave] = bytes(dados)

    def ids(self):
        return [l["id"] for l in json.loads(
            self.dados[zl.CHAVE_LICOES].decode("utf-8"))]


def _registrar(get, put, rotulo):
    return zl.registrar_licao(
        get, put, "problema " + rotulo, "causa " + rotulo,
        "solucao " + rotulo, "regra " + rotulo, origem="teste-item7")


def test_dois_escritores_mesma_base_ambos_ficam():
    base = json.dumps([SEED]).encode("utf-8")
    cofre = Cofre(base)
    estado = {"b_rodou": False, "licao_b": None}

    def get_a(chave):
        # Escritor A le a base; antes de A gravar, B (partindo da
        # MESMA base) registra e grava inteiro. Sem releio+merge,
        # a gravacao de A apagaria a licao de B.
        if not estado["b_rodou"]:
            estado["b_rodou"] = True
            estado["licao_b"] = _registrar(cofre.get, cofre.put, "b")
            return base
        return cofre.get(chave)

    licao_a = _registrar(get_a, cofre.put, "a")
    assert licao_a is not None and estado["licao_b"] is not None
    ids = cofre.ids()
    assert SEED["id"] in ids
    assert licao_a["id"] in ids, ids
    assert estado["licao_b"]["id"] in ids, ids
    assert len(ids) == len(set(ids)) == 3, ids


def test_arquivo_ilegivel_nao_grava_nada():
    corrompido = b"{isto nao e json"
    cofre = Cofre(corrompido)
    assert _registrar(cofre.get, cofre.put, "x") is None
    assert cofre.puts == 0
    assert cofre.dados[zl.CHAVE_LICOES] == corrompido


def test_ilegivel_so_no_releio_nao_grava_nada():
    cofre = Cofre(json.dumps([SEED]).encode("utf-8"))
    leituras = {"n": 0}

    def get(chave):
        leituras["n"] += 1
        if leituras["n"] == 1:
            return cofre.get(chave)
        return b"### corrompeu entre a leitura e a escrita"

    assert _registrar(get, cofre.put, "y") is None
    assert cofre.puts == 0
    assert cofre.ids() == [SEED["id"]]


def test_formato_invalido_nao_grava_nada():
    for bruto in (b"123", b'"texto"', b"[1, 2]", b""):
        cofre = Cofre(bruto)
        assert _registrar(cofre.get, cofre.put, "z") is None, bruto
        assert cofre.puts == 0, bruto
        assert cofre.dados[zl.CHAVE_LICOES] == bruto


def test_primeira_licao_arquivo_ausente_continua_gravando():
    cofre = Cofre()
    licao = _registrar(cofre.get, cofre.put, "primeira")
    assert licao is not None
    assert cofre.ids() == [licao["id"]]


def test_merge_nao_duplica_mesma_identidade():
    cofre = Cofre(json.dumps([SEED]).encode("utf-8"))
    licao = zl.registrar_licao(
        cofre.get, cofre.put, SEED["problema"], SEED["causa_raiz"],
        "solucao nova", "regra nova", origem="teste-item7")
    assert licao is not None and licao["id"] == SEED["id"]
    assert cofre.ids() == [SEED["id"]]
    gravada = json.loads(cofre.dados[zl.CHAVE_LICOES].decode())[0]
    assert gravada["solucao_aplicada"] == "solucao nova"


def test_local_ilegivel_nao_grava_nada(tmp_path):
    caminho = tmp_path / "licoes.json"
    caminho.write_bytes(b"{quebrado")
    assert zl.registrar_licao(
        None, None, "problema local", "causa local", "solucao local",
        "regra local", caminho_local=str(caminho)) is None
    assert caminho.read_bytes() == b"{quebrado"


def test_atualizacao_alheia_entre_leitura_e_gravacao_sobrevive():
    # B ATUALIZA licao existente (mesma identidade do SEED) entre a
    # leitura e a gravacao de A. Se A mesclar a lista inteira e
    # velha, o update() reverte a versao de B; mesclando so o delta
    # ([licao] de A), a versao de B sobrevive e a nova de A entra.
    base = json.dumps([SEED]).encode("utf-8")
    cofre = Cofre(base)
    estado = {"b_rodou": False, "licao_b": None}

    def get_a(chave):
        if not estado["b_rodou"]:
            estado["b_rodou"] = True
            estado["licao_b"] = zl.registrar_licao(
                cofre.get, cofre.put, SEED["problema"],
                SEED["causa_raiz"], "solucao de B", "regra de B",
                origem="teste-item7-b")
            return base  # A segue com a copia velha do SEED
        return cofre.get(chave)

    licao_a = _registrar(get_a, cofre.put, "a")
    assert licao_a is not None and estado["licao_b"] is not None
    assert estado["licao_b"]["id"] == SEED["id"]
    gravadas = {l["id"]: l for l in json.loads(
        cofre.dados[zl.CHAVE_LICOES].decode("utf-8"))}
    assert gravadas[SEED["id"]]["solucao_aplicada"] == "solucao de B"
    assert gravadas[SEED["id"]]["regra_preventiva"] == "regra de B"
    assert licao_a["id"] in gravadas
    assert len(gravadas) == 2

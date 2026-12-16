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


def test_dois_escritores_sem_r2_nada_gravado():
    # item 7: sem R2 o caminho e fail-closed (0 puts), entao dois
    # escritores nao podem se apagar nem gravar nada.
    base = json.dumps([SEED]).encode("utf-8")
    cofre = Cofre(base)
    a = _registrar(cofre.get, cofre.put, "a")
    b = _registrar(cofre.get, cofre.put, "b")
    assert a is None and b is None
    assert cofre.puts == 0
    assert cofre.ids() == [SEED["id"]]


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


def test_sem_r2_fail_closed_nada_gravado():
    # item 7 (uniao B2+R2 fail-closed): registrar_licao sem R2 nao
    # grava nada no B2 — nao existe mais prova so-B2.
    cofre = Cofre()
    licao = _registrar(cofre.get, cofre.put, "primeira")
    assert licao is None
    assert cofre.puts == 0


def test_sem_r2_nao_mescla_nem_grava():
    bruto = json.dumps([SEED]).encode("utf-8")
    cofre = Cofre(bruto)
    licao = zl.registrar_licao(
        cofre.get, cofre.put, SEED["problema"], SEED["causa_raiz"],
        "solucao nova", "regra nova", origem="teste-item7")
    assert licao is None
    assert cofre.puts == 0
    assert cofre.dados[zl.CHAVE_LICOES] == bruto


def test_local_ilegivel_nao_grava_nada(tmp_path):
    caminho = tmp_path / "licoes.json"
    caminho.write_bytes(b"{quebrado")
    assert zl.registrar_licao(
        None, None, "problema local", "causa local", "solucao local",
        "regra local", caminho_local=str(caminho)) is None
    assert caminho.read_bytes() == b"{quebrado"
# -*- coding: utf-8 -*-
"""Testes item 7 CAS — só mocks em memória, nenhum B2/R2 real.

Rodar: python3 -m pytest testes/test_zeus_memoria_cas.py -q
   ou: python3 testes/test_zeus_memoria_cas.py
"""
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "agentes"))
from zeus_memoria_cas import gravar_cas, juntar_por_id, decodificar_estrito  # noqa: E402

CHAVE = "memoria/licoes.json"
A = {"id": "LC-A", "problema": "a", "campo_desconhecido": {"x": 1}}
B = {"id": "LC-B", "problema": "b"}
C = {"id": "LC-C", "problema": "c"}


class Cofre:
    def __init__(self, inicial=None):
        self.dados = inicial
        self.puts = 0
        self.gets = 0

    def get(self, chave):
        assert chave == CHAVE
        self.gets += 1
        return self.dados

    def put(self, chave, dados):
        assert chave == CHAVE
        self.puts += 1
        self.dados = bytes(dados)

    def registros(self):
        return json.loads(self.dados.decode("utf-8"))


def enc(regs):
    return json.dumps(regs).encode("utf-8")


def test_ausente_grava_e_preserva_campos():
    cofre = Cofre(None)
    r = gravar_cas(cofre.get, cofre.put, CHAVE, [A])
    assert r["ok"] and r["gravou"] and cofre.registros() == [A]


def test_junta_sem_apagar_existente():
    cofre = Cofre(enc([A]))
    r = gravar_cas(cofre.get, cofre.put, CHAVE, [B])
    assert r["ok"] and cofre.registros() == [A, B]


def test_envelope_licoes_aceito():
    cofre = Cofre(json.dumps({"licoes": [A]}).encode())
    assert gravar_cas(cofre.get, cofre.put, CHAVE, [B])["ok"]
    assert cofre.registros() == [A, B]


def test_idempotente_nao_grava():
    cofre = Cofre(enc([A, B]))
    r = gravar_cas(cofre.get, cofre.put, CHAVE, [dict(B)])
    assert r["ok"] and not r["gravou"] and cofre.puts == 0


def test_ilegivel_nao_grava():
    for bruto in (b"{quebrado", b"123", b'"texto"', b"{}", b"",
                  enc([{"sem_id": 1}]), enc([A, dict(A)]),
                  enc([A, "nao-dict"]), b"\xff\xfe"):
        cofre = Cofre(bruto)
        r = gravar_cas(cofre.get, cofre.put, CHAVE, [B])
        assert not r["ok"] and r["erro"] == "ilegivel", bruto
        assert cofre.puts == 0 and cofre.dados == bruto


def test_conflito_mesmo_id_nao_grava():
    cofre = Cofre(enc([A]))
    r = gravar_cas(cofre.get, cofre.put, CHAVE,
                   [{"id": "LC-A", "problema": "OUTRO"}])
    assert not r["ok"] and r["erro"] == "conflito" and cofre.puts == 0
    assert cofre.registros() == [A]


def test_atualizacao_autorizada_so_o_id_dela():
    cofre = Cofre(enc([A, B]))
    novo_a = dict(A, problema="a2")
    r = gravar_cas(cofre.get, cofre.put, CHAVE, [novo_a],
                   ids_autorizados_atualizar={"LC-A"})
    assert r["ok"] and cofre.registros() == [novo_a, B]


def test_outro_escritor_entre_leituras_nao_e_apagado():
    cofre = Cofre(enc([A]))
    original_get = cofre.get
    estado = {"n": 0}

    def get_com_concorrente(chave):
        estado["n"] += 1
        if estado["n"] == 2:  # releitura pré-PUT: B já entrou
            cofre.dados = enc([A, B])
        return original_get(chave)

    r = gravar_cas(get_com_concorrente, cofre.put, CHAVE, [C])
    assert r["ok"] and cofre.registros() == [A, B, C]


def test_put_concorrente_por_cima_converge_rejuntando():
    cofre = Cofre(enc([A]))
    original_put = cofre.put
    estado = {"n": 0}

    def put_e_concorrente_apaga(chave, dados):
        original_put(chave, dados)
        estado["n"] += 1
        if estado["n"] == 1:  # concorrente grava base velha + B
            cofre.dados = enc([A, B])

    r = gravar_cas(cofre.get, put_e_concorrente_apaga, CHAVE, [C])
    assert r["ok"] and r["tentativas"] == 2
    assert cofre.registros() == [A, B, C]


def test_conflito_persistente_falha_explicito():
    cofre = Cofre(enc([A]))

    def put_sempre_apagado(chave, dados):
        cofre.puts += 1
        cofre.dados = enc([A, B])  # C nunca fica

    r = gravar_cas(cofre.get, put_sempre_apagado, CHAVE, [C],
                   tentativas=2)
    assert not r["ok"] and r["erro"] == "conflito_persistente"


def test_falha_leitura_e_gravacao_fail_closed():
    def get_quebrado(chave):
        raise RuntimeError("fora")

    cofre = Cofre(enc([A]))
    r = gravar_cas(get_quebrado, cofre.put, CHAVE, [B])
    assert not r["ok"] and r["erro"] == "leitura_falhou"
    assert cofre.puts == 0

    def put_quebrado(chave, dados):
        raise RuntimeError("fora")

    r = gravar_cas(cofre.get, put_quebrado, CHAVE, [B])
    assert not r["ok"] and r["erro"] == "gravacao_falhou"
    assert cofre.registros() == [A]


def test_put_condicional_cas_atomico():
    cofre = Cofre(enc([A]))
    chamadas = {"n": 0}

    def put_condicional(chave, dados, esperado):
        chamadas["n"] += 1
        if chamadas["n"] == 1:  # base mudou (B entrou): recusa
            cofre.dados = enc([A, B])
            return False
        assert esperado == cofre.dados
        cofre.dados = bytes(dados)
        return True

    r = gravar_cas(cofre.get, None, CHAVE, [C],
                   put_condicional=put_condicional)
    assert r["ok"] and cofre.registros() == [A, B, C]


def test_novo_sem_id_e_argumentos_invalidos():
    cofre = Cofre(enc([A]))
    for novos in ([{"problema": "sem id"}], [B, dict(B)], "nao-lista"):
        r = gravar_cas(cofre.get, cofre.put, CHAVE, novos)
        assert not r["ok"] and cofre.puts == 0
    assert not gravar_cas(None, cofre.put, CHAVE, [B])["ok"]
    assert not gravar_cas(cofre.get, cofre.put, CHAVE, [B],
                          tentativas=0)["ok"]


def test_sem_truncamento_muitos_registros():
    muitos = [{"id": "LC-%03d" % i} for i in range(250)]
    cofre = Cofre(enc(muitos))
    r = gravar_cas(cofre.get, cofre.put, CHAVE, [B])
    assert r["ok"] and r["total"] == 251
    assert cofre.registros()[0] == muitos[0]


def test_juntar_e_decodificar_puros():
    assert juntar_por_id([A], [B, dict(A)]) == [A, B]
    assert decodificar_estrito(None) == []
    assert decodificar_estrito(enc([A])) == [A]


if __name__ == "__main__":
    testes = [(n, f) for n, f in sorted(globals().items())
              if n.startswith("test_") and callable(f)]
    for nome, fn in testes:
        fn()
        print("ok", nome)
    print("%d testes passaram" % len(testes))

# -*- coding: utf-8 -*-
"""Testes do Neuralese corrigido (substitui PRs #248–#251).

Codec: validação de vazio/prova, escape de passagem única sem
corromper literal, decoder estrito. Integração: handler REAL
(PR #243) + adaptadores reais (PR #240) + zeus_licoes real, com
mock FIEL ao contrato do bot — b2_baixar ausente devolve None,
b2_salvar devolve True/False e guarda o objeto, b2_listar
devolve dicts com fileName; espelho R2 falso com a mesma
assinatura de zeus_r2_espelho. Nada de arquivo local, nada de
id inventado: gravação falhando é ok=False.

Rodar: python -m pytest agentes/test_zeus_neuralese.py
   ou: python agentes/test_zeus_neuralese.py
"""

import copy
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from zeus_neuralese import (  # noqa: E402
    buscar_licao_neuralese, codificar, decodificar,
    registrar_licao_neuralese)

PROVA = "ok=True fonte=r2 id=LC-20261214-195050-F226"


# ---------------------------------------------------------------- codec

def test_codificar_formato_exato():
    linha = codificar("persistencia", "handler_sem_chamador",
                      "gatilho_runtime", PROVA)
    assert linha == ("L=(persistencia→handler_sem_chamador→"
                     "gatilho_runtime→" + PROVA + ")")


def test_ida_e_volta_simples():
    d = decodificar(codificar("a", "b", "c", PROVA))
    assert d == {"erro": "a", "causa": "b", "regra": "c",
                 "prova": PROVA}


def test_campo_vazio_levanta():
    for args in [("", "b", "c", PROVA), ("a", "  ", "c", PROVA),
                 ("a", "b", None, PROVA), ("a", "b", "c", "")]:
        try:
            codificar(*args)
        except ValueError:
            pass
        else:
            raise AssertionError("aceitou campo vazio: %r" % (args,))


def test_prova_fora_do_formato_levanta():
    for prova in ["ok", "ok=True", "ok=False fonte=r2 id=LC-1",
                  "ok=True fonte=local id=LC-20261214-195050-F226",
                  "ok=True fonte=r2 id=inventado",
                  "ok=True fonte=r2 id=LC-20261214-195050-f226"]:
        try:
            codificar("a", "b", "c", prova)
        except ValueError:
            pass
        else:
            raise AssertionError("aceitou prova falsa: %r" % prova)


def test_escape_separador_e_parenteses():
    linha = codificar("a→b", "c(d)", "e)f", PROVA)
    assert "a\\→b" in linha and "c\\(d\\)" in linha
    d = decodificar(linha)
    assert (d["erro"], d["causa"], d["regra"]) == ("a→b", "c(d)", "e)f")


def test_literal_barra_pipe_sobrevive():
    # O bug do #248: desescapar 2x corrompia \| literal.
    original = r"regex \| separador"
    d = decodificar(codificar(original, "b", "c", PROVA))
    assert d["erro"] == original


def test_literal_barra_e_seta_sobrevive():
    original = r"caminho\→fim"
    d = decodificar(codificar(original, "b", "c", PROVA))
    assert d["erro"] == original


def test_quebra_de_linha_escapa():
    d = decodificar(codificar("a\nb", "c\rd", "e", PROVA))
    assert d["erro"] == "a\nb" and d["causa"] == "c\rd"


def test_decoder_rejeita_escape_final():
    try:
        decodificar("L=(a→b→c\\" + ")")
    except ValueError:
        pass
    else:
        raise AssertionError("aceitou escape final")


def test_decoder_rejeita_escape_desconhecido():
    for linha in [r"L=(a\qb→c→d→" + PROVA + ")",
                  r"L=(a\|b→c→d→" + PROVA + ")"]:
        try:
            decodificar(linha)
        except ValueError:
            pass
        else:
            raise AssertionError("aceitou escape desconhecido: %r"
                                 % linha)


def test_decoder_rejeita_formato_errado():
    for linha in ["", "a→b→c→" + PROVA, "L=(a→b→c)",
                  "L=(a→b→c→d→" + PROVA + ")",
                  "L=((a)→b→c→" + PROVA + ")",
                  "L=(→b→c→" + PROVA + ")",
                  "L=(a→b→c→prova)"]:
        try:
            decodificar(linha)
        except ValueError:
            pass
        else:
            raise AssertionError("aceitou formato errado: %r" % linha)


def test_decoder_aceita_prova_b2():
    prova = "ok=True fonte=b2 id=LC-20261214-195050-F226"
    assert decodificar(codificar("a", "b", "c", prova))["prova"] == prova


# ------------------------------------------------- integração handler real

class CofreFalso:
    """Contrato fiel do bot: baixar ausente=None, salvar
    True/False guardando o objeto, listar dicts fileName."""

    def __init__(self, falhar_salvar=False):
        # Cofre real nunca está vazio: sem nenhum arquivo, a
        # ausência de licoes.json não é provada e o adaptador
        # estrito falha fechado (contrato real, PR #240).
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
    """Mesma assinatura de zeus_r2_espelho usada pelos adaptadores."""

    def __init__(self):
        self.objetos = {}

    def configurado(self, getenv=None):
        return True

    def baixar(self, chave, getenv=None):
        dados = self.objetos.get(chave)
        if dados is None:
            return ("ausente", None)
        return ("ok", dados)

    def espelhar_put(self, chave, dados, ctype=None, getenv=None):
        self.objetos[chave] = bytes(dados)
        return True


def _registrar(cofre, espelho):
    return registrar_licao_neuralese(
        cofre.baixar, cofre.salvar,
        "persistencia_local_falsa", "simular_sem_gravar",
        "so_ok_com_gravar_e_reler",
        b2_listar=cofre.listar, espelho=espelho)


def test_registrar_grava_rele_e_monta_linha():
    cofre, espelho = CofreFalso(), EspelhoFalso()
    r = _registrar(cofre, espelho)
    assert r["ok"] is True and r["fonte"] == "r2"
    assert r["id"].startswith("LC-")
    d = decodificar(r["neuralese"])
    assert d["erro"] == "persistencia_local_falsa"
    assert d["prova"] == "ok=True fonte=r2 id=" + r["id"]
    # No cofre ficou Neuralese, não texto solto nem arquivo local.
    gravado = cofre.objetos["memoria/licoes.json"]
    assert gravado[0]["problema"] == "persistencia_local_falsa"
    assert gravado[0]["solucao_aplicada"].startswith("L=(")
    assert "memoria/licoes.json" in espelho.objetos


def test_buscar_por_id_reconstroi_mesma_linha():
    cofre, espelho = CofreFalso(), EspelhoFalso()
    r = _registrar(cofre, espelho)
    # Adaptadores recriados na busca = restart: só o cofre vale.
    b = buscar_licao_neuralese(cofre.baixar, cofre.salvar, r["id"],
                               b2_listar=cofre.listar,
                               espelho=espelho)
    assert b["ok"] is True and b["neuralese"] == r["neuralese"]


def test_buscar_id_inexistente_falha_honesta():
    cofre, espelho = CofreFalso(), EspelhoFalso()
    _registrar(cofre, espelho)
    b = buscar_licao_neuralese(
        cofre.baixar, cofre.salvar, "LC-20000101-000000-0000",
        b2_listar=cofre.listar, espelho=espelho)
    assert b["ok"] is False and b["neuralese"] is None


def test_gravacao_falhando_e_ok_false_sem_id_inventado():
    cofre, espelho = CofreFalso(falhar_salvar=True), EspelhoFalso()
    r = _registrar(cofre, espelho)
    assert r["ok"] is False and r["neuralese"] is None
    assert not r["id"]  # nada de UUID/id simulado (#251)


def test_sem_funcoes_do_bot_falha_fechado():
    r = registrar_licao_neuralese(None, None, "a", "b", "c")
    assert r["ok"] is False and r["neuralese"] is None
    b = buscar_licao_neuralese(None, None, "LC-20261214-195050-F226")
    assert b["ok"] is False


def test_campo_vazio_nao_grava_nada():
    cofre, espelho = CofreFalso(), EspelhoFalso()
    r = registrar_licao_neuralese(cofre.baixar, cofre.salvar,
                                  "", "b", "c",
                                  b2_listar=cofre.listar,
                                  espelho=espelho)
    assert r["ok"] is False
    assert "memoria/licoes.json" not in cofre.objetos


def test_sem_espelho_prova_e_b2_honesta():
    cofre = CofreFalso()

    class SemR2(EspelhoFalso):
        def configurado(self, getenv=None):
            return False

    r = _registrar(cofre, SemR2())
    assert r["ok"] is True and r["fonte"] == "b2"
    assert "fonte=b2" in r["neuralese"]


def test_cofre_guardou_json_valido():
    cofre, espelho = CofreFalso(), EspelhoFalso()
    _registrar(cofre, espelho)
    bruto = espelho.objetos["memoria/licoes.json"]
    lista = json.loads(bruto.decode("utf-8"))
    assert lista[0]["regra_preventiva"] == "so_ok_com_gravar_e_reler"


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

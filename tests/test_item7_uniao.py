# -*- coding: utf-8 -*-
"""Item 7 correção Toqi 16/12 — união B2∪R2 fail-closed + CAS.

Casos exigidos: legado só-B2 preservado na união (nos DOIS
lados), B2 ilegível => 0 puts, R2 ilegível => 0 puts, escritor
fora do CAS bloqueado. Mais: conflito de id entre fontes,
dedup sobre a união, barreira de 2 escritores, caminho plain
r2_get/r2_put, adaptadores reais (registrar_licao_real).
Só mocks em memória: nenhum B2/R2 real, nenhuma gravação em
produção. Rodar: python3 tests/test_item7_uniao.py
"""
import hashlib
import json
import os
import sys
import threading

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "agentes"))
import zeus_adaptadores_licoes as adp  # noqa: E402
import zeus_licoes as lic  # noqa: E402
import zeus_memoria_cas as cas  # noqa: E402
import zeus_r2_espelho as esp  # noqa: E402

CHAVE = "memoria/licoes.json"


def reg(rid, problema=None):
    return {"id": rid, "problema": problema or ("problema " + rid),
            "causa_raiz": "causa " + rid,
            "solucao_aplicada": "solucao " + rid,
            "regra_preventiva": "regra " + rid,
            "data": "2026-12-10", "origem": "teste",
            "resultado": "aplicada"}


LEGADO_B2 = reg("LC-LEGADO-B2")   # só existe no B2 (o buraco)
SO_R2 = reg("LC-SO-R2")           # só existe no R2
COMUM = reg("LC-COMUM")           # nos dois, idêntico


def enc(regs):
    return json.dumps(regs).encode("utf-8")


class CofreB2:
    """B2 mock: get/put crus contando puts (thread-safe)."""

    def __init__(self, inicial=None):
        self.dados = inicial
        self.puts = 0
        self.lock = threading.Lock()

    def get(self, chave):
        assert chave == CHAVE
        with self.lock:
            return self.dados

    def put(self, chave, dados):
        assert chave == CHAVE
        with self.lock:
            self.puts += 1
            self.dados = bytes(dados)

    def registros(self):
        return json.loads(self.dados.decode("utf-8"))

    def ids(self):
        return [r["id"] for r in self.registros()]


class CofreR2:
    """R2 mock com ETag + If-Match de verdade (412 se mudou)."""

    def __init__(self, inicial=None):
        self.dados = inicial
        self.puts_ok = 0
        self.conflitos = 0
        self.lock = threading.Lock()

    def _etag(self):
        if self.dados is None:
            return None
        return '"%s"' % hashlib.sha256(self.dados).hexdigest()[:16]

    def get_etag(self, chave):
        assert chave == CHAVE
        with self.lock:
            return self.dados, self._etag()

    def put_condicional(self, chave, dados, etag_esperado):
        assert chave == CHAVE
        with self.lock:
            if etag_esperado != self._etag():
                self.conflitos += 1
                return "conflito", None
            self.dados = bytes(dados)
            self.puts_ok += 1
            return "ok", self._etag()

    def get(self, chave):
        assert chave == CHAVE
        with self.lock:
            return self.dados

    def put(self, chave, dados):
        assert chave == CHAVE
        with self.lock:
            self.puts_ok += 1
            self.dados = bytes(dados)

    def registros(self):
        return json.loads(self.dados.decode("utf-8"))

    def ids(self):
        return [r["id"] for r in self.registros()]


def registrar(b2, r2, problema="problema novo", causa="causa nova"):
    return lic.registrar_licao_com_prova(
        b2.get, b2.put, problema, causa, "solucao nova", "regra nova",
        r2_get_etag=r2.get_etag, r2_put_condicional=r2.put_condicional)


def test_legado_so_b2_preservado_na_uniao_nos_dois_lados():
    b2 = CofreB2(enc([LEGADO_B2, COMUM]))
    r2 = CofreR2(enc([COMUM, SO_R2]))
    r = registrar(b2, r2)
    assert r["ok"], r
    esperado = {"LC-LEGADO-B2", "LC-COMUM", "LC-SO-R2", r["licao"]["id"]}
    assert set(b2.ids()) == esperado, b2.ids()
    assert set(r2.ids()) == esperado, r2.ids()
    # Conteúdo intacto, não só o id.
    assert LEGADO_B2 in r2.registros() and SO_R2 in b2.registros()
    assert r["uniao"]["so_b2"] == ["LC-LEGADO-B2"]
    assert r["uniao"]["so_r2"] == ["LC-SO-R2"]
    assert r["uniao"]["total"] == 4
    # R2-first agora enxerga o legado (não está mais escondido).
    achada, fonte = lic.buscar_licao_por_id(
        "LC-LEGADO-B2", r2_get=r2.get, b2_get=None)
    assert achada == LEGADO_B2 and fonte == "r2"


def test_b2_ilegivel_zero_puts_nas_duas():
    for bruto in (b"{quebrado", b"123", enc([{"sem_id": 1}]),
                  enc([COMUM, dict(COMUM)]), b"", b"\xff\xfe"):
        b2 = CofreB2(bruto)
        r2 = CofreR2(enc([SO_R2]))
        antes_r2 = r2.dados
        r = registrar(b2, r2)
        assert not r["ok"] and "preflight B2" in r["erro"], (bruto, r)
        assert b2.puts == 0 and r2.puts_ok == 0
        assert b2.dados == bruto and r2.dados == antes_r2

    def b2_get_quebrado(chave):
        raise RuntimeError("B2 fora")

    b2 = CofreB2(enc([LEGADO_B2]))
    r2 = CofreR2(enc([SO_R2]))
    r = lic.registrar_licao_com_prova(
        b2_get_quebrado, b2.put, "p", "c", "s", "r",
        r2_get_etag=r2.get_etag, r2_put_condicional=r2.put_condicional)
    assert not r["ok"] and b2.puts == 0 and r2.puts_ok == 0


def test_r2_ilegivel_zero_puts_nas_duas():
    for bruto in (b"{quebrado", enc([{"sem_id": 1}]),
                  enc([SO_R2, dict(SO_R2)])):
        b2 = CofreB2(enc([LEGADO_B2]))
        antes_b2 = b2.dados
        r2 = CofreR2(bruto)
        r = registrar(b2, r2)
        assert not r["ok"] and "preflight R2" in r["erro"], (bruto, r)
        assert b2.puts == 0 and r2.puts_ok == 0
        assert b2.dados == antes_b2 and r2.dados == bruto

    # R2 existente sem ETag: fail-closed, 0 puts.
    b2 = CofreB2(enc([LEGADO_B2]))
    puts = {"n": 0}

    def put_c(chave, dados, esperado):
        puts["n"] += 1
        return "ok", '"x"'

    r = lic.registrar_licao_com_prova(
        b2.get, b2.put, "p", "c", "s", "r",
        r2_get_etag=lambda chave: (enc([SO_R2]), None),
        r2_put_condicional=put_c)
    assert not r["ok"] and b2.puts == 0 and puts["n"] == 0


def test_conflito_mesmo_id_entre_fontes_zero_puts():
    divergente = dict(COMUM, problema="OUTRA versao do mesmo id")
    b2 = CofreB2(enc([COMUM]))
    r2 = CofreR2(enc([divergente]))
    r = registrar(b2, r2)
    assert not r["ok"] and "conflito na uniao" in r["erro"], r
    assert b2.puts == 0 and r2.puts_ok == 0
    assert b2.registros() == [COMUM] and r2.registros() == [divergente]


def test_dedup_sobre_a_uniao_atualiza_mesmo_id():
    # Identidade (problema+causa) só existe no R2: atualiza lá e
    # reconcilia no B2 com o MESMO id, sem duplicar.
    b2 = CofreB2(enc([LEGADO_B2]))
    r2 = CofreR2(enc([SO_R2]))
    r = lic.registrar_licao_com_prova(
        b2.get, b2.put, SO_R2["problema"], SO_R2["causa_raiz"],
        "solucao atualizada", "regra atualizada",
        r2_get_etag=r2.get_etag, r2_put_condicional=r2.put_condicional)
    assert r["ok"] and r["licao"]["id"] == "LC-SO-R2", r
    assert set(b2.ids()) == {"LC-LEGADO-B2", "LC-SO-R2"}
    assert set(r2.ids()) == {"LC-LEGADO-B2", "LC-SO-R2"}
    for regs in (b2.registros(), r2.registros()):
        atual = [x for x in regs if x["id"] == "LC-SO-R2"][0]
        assert atual["solucao_aplicada"] == "solucao atualizada"


def test_escritor_fora_do_cas_bloqueado():
    # 1) registrar_licao direto no B2: None, 0 puts.
    b2 = CofreB2(enc([LEGADO_B2]))
    assert lic.registrar_licao(
        b2.get, b2.put, "problema direto", "causa direta",
        "solucao direta", "regra direta") is None
    assert b2.puts == 0 and b2.registros() == [LEGADO_B2]

    # 2) Espelho R2: PUT/DELETE cegos na chave recusados sem
    #    chamar o transporte; outra chave segue funcionando.
    chamadas = []

    def transporte(method, url, headers, dados, timeout):
        chamadas.append(method)
        return 200, {}, b""

    cfg = {"account_id": "acc", "access_key": "ak",
           "secret_key": "sk", "bucket": "bk"}
    esp.definir_transporte(transporte)
    try:
        assert esp.put(CHAVE, enc([COMUM]), cfg=cfg) is False
        assert esp.delete(CHAVE, cfg=cfg) is False
        assert chamadas == []
        assert esp.put("memoria/fatos.json", b"{}", cfg=cfg) is True
        assert chamadas == ["PUT"]
    finally:
        esp.definir_transporte(None)
        esp.resetar_config()

    # 3) Reconciliação por frescor e cura: bloqueadas na chave.
    escreveu = {"n": 0}

    def escrever_b2(chave, dados):
        escreveu["n"] += 1
        return True

    r = esp.reconciliar_chave(
        CHAVE, lambda chave: ("ok", [LEGADO_B2]), escrever_b2)
    assert r == {"acao": "bloqueado_cas", "chave": CHAVE}
    assert escreveu["n"] == 0
    assert esp.marcar_cura_b2(CHAVE) is False
    fila = {"chaves": [CHAVE]}
    esp._cura_ler_orig = esp._cura_ler
    esp._cura_salvar_orig = esp._cura_salvar
    try:
        esp._cura_ler = lambda: list(fila["chaves"])
        esp._cura_salvar = lambda chaves: fila.update(chaves=chaves)
        resumo = esp.curar_b2_pendente(escrever_b2)
    finally:
        esp._cura_ler = esp._cura_ler_orig
        esp._cura_salvar = esp._cura_salvar_orig
    assert resumo["bloqueadas_cas"] == 1 and escreveu["n"] == 0
    assert fila["chaves"] == []

    # 4) Adaptadores: puts cegos públicos recusam a chave.
    salvou = {"n": 0}

    def b2_salvar(chave, obj):
        salvou["n"] += 1
        return True

    for fabrica in (lambda: adp.criar_b2_put(b2_salvar),
                    lambda: adp.criar_r2_put(espelho=_EspelhoFake())):
        put = fabrica()
        try:
            put(CHAVE, enc([COMUM]))
            raise AssertionError("put cego devia recusar licoes")
        except RuntimeError as exc:
            assert "bloqueada" in str(exc)
    assert salvou["n"] == 0


class _EspelhoFake:
    """Espelho falso p/ adaptadores: R2 condicional em memória."""

    def __init__(self, inicial=None):
        self.cofre = CofreR2(inicial)
        self.espelhar_put_chamadas = 0

    def configurado(self, getenv=None):
        return True

    def baixar(self, chave, getenv=None):
        dados = self.cofre.get(chave)
        return ("ok", dados) if dados is not None else ("ausente", None)

    def baixar_com_etag(self, chave, getenv=None):
        dados, etag = self.cofre.get_etag(chave)
        if dados is None:
            return "ausente", None, None
        return "ok", dados, etag

    def espelhar_put(self, chave, dados, ctype=None, getenv=None):
        self.espelhar_put_chamadas += 1
        self.cofre.put(chave, dados)
        return True

    def espelhar_put_condicional(self, chave, dados, etag_esperado,
                                 ctype=None, getenv=None):
        return self.cofre.put_condicional(chave, dados, etag_esperado)


def test_adaptadores_reais_uniao_sem_put_cego():
    espelho = _EspelhoFake(enc([SO_R2]))
    b2 = CofreB2(enc([LEGADO_B2]))

    def b2_baixar(chave):
        return b2.get(chave)

    def b2_salvar(chave, obj):
        b2.put(chave, json.dumps(obj).encode("utf-8"))
        return True

    def b2_listar(prefixo):
        return [{"fileName": CHAVE}]

    adaptadores = adp.criar_adaptadores(
        b2_baixar, b2_salvar, b2_listar, espelho=espelho)
    assert adaptadores["r2_put"] is None  # cego não é exposto
    assert adaptadores["r2_put_condicional"] is not None

    r = adp.registrar_licao_real(
        b2_baixar, b2_salvar, "problema real", "causa real",
        "solucao real", "regra real", b2_listar=b2_listar,
        espelho=espelho)
    assert r["ok"], r
    esperado = {"LC-LEGADO-B2", "LC-SO-R2", r["licao"]["id"]}
    assert set(b2.ids()) == esperado
    assert set(espelho.cofre.ids()) == esperado
    assert espelho.espelhar_put_chamadas == 0  # nunca put cego


def test_barreira_dois_escritores_uniao_completa():
    b2 = CofreB2(enc([LEGADO_B2, COMUM]))
    r2 = CofreR2(enc([COMUM, SO_R2]))
    barreira = threading.Barrier(2)
    resultados = {}

    def escritor(nome):
        barreira.wait(timeout=10)
        resultados[nome] = registrar(
            b2, r2, problema="problema " + nome, causa="causa " + nome)

    ts = [threading.Thread(target=escritor, args=("a",)),
          threading.Thread(target=escritor, args=("b",))]
    for t in ts:
        t.start()
    for t in ts:
        t.join(timeout=20)
    assert all(r["ok"] for r in resultados.values()), resultados
    esperado = {"LC-LEGADO-B2", "LC-COMUM", "LC-SO-R2",
                resultados["a"]["licao"]["id"],
                resultados["b"]["licao"]["id"]}
    assert set(b2.ids()) == esperado, b2.ids()
    assert set(r2.ids()) == esperado, r2.ids()
    assert len(b2.ids()) == len(esperado)  # sem duplicado
    assert len(r2.ids()) == len(esperado)


def test_caminho_plain_r2_tambem_reconcilia():
    b2 = CofreB2(enc([LEGADO_B2]))
    r2 = CofreR2(enc([SO_R2]))
    r = lic.registrar_licao_com_prova(
        b2.get, b2.put, "problema plain", "causa plain",
        "solucao plain", "regra plain",
        r2_get=r2.get, r2_put=r2.put)
    assert r["ok"], r
    esperado = {"LC-LEGADO-B2", "LC-SO-R2", r["licao"]["id"]}
    assert set(b2.ids()) == esperado and set(r2.ids()) == esperado


def test_ambos_ausentes_e_um_lado_ausente():
    b2, r2 = CofreB2(None), CofreR2(None)
    r = registrar(b2, r2)
    assert r["ok"] and b2.ids() == r2.ids() == [r["licao"]["id"]]
    assert r["uniao"] == {"total": 1, "so_b2": [], "so_r2": []}

    b2, r2 = CofreB2(enc([LEGADO_B2])), CofreR2(None)
    r = registrar(b2, r2, problema="outro problema", causa="outra causa")
    assert r["ok"], r
    assert set(r2.ids()) == {"LC-LEGADO-B2", r["licao"]["id"]}


def test_campos_recusados_zero_puts():
    b2 = CofreB2(enc([LEGADO_B2]))
    r2 = CofreR2(enc([SO_R2]))
    r = lic.registrar_licao_com_prova(
        b2.get, b2.put, "a senha vazou", "causa", "solucao", "regra",
        r2_get_etag=r2.get_etag, r2_put_condicional=r2.put_condicional)
    assert not r["ok"] and b2.puts == 0 and r2.puts_ok == 0


def test_unir_fontes_puro():
    assert cas.unir_fontes([[COMUM], [LEGADO_B2, dict(COMUM)]]) == \
        [COMUM, LEGADO_B2]
    try:
        cas.unir_fontes([[COMUM], [dict(COMUM, problema="outro")]])
        raise AssertionError("conflito devia levantar")
    except cas.ConflitoMemoria:
        pass
    autoritativo = dict(COMUM, problema="versao desta escrita")
    assert cas.unir_fontes(
        [[COMUM], [dict(COMUM, problema="velha")]],
        autoritativos={"LC-COMUM": autoritativo}) == [autoritativo]


def test_legado_que_entra_no_b2_no_meio_e_reconciliado():
    # Escritor externo grava so-B2 DEPOIS do CAS R2 desta rodada:
    # a rodada seguinte rele os dois, rejunta e leva p/ o R2.
    legado2 = reg("LC-LEGADO-2")
    b2 = CofreB2(enc([LEGADO_B2]))
    r2 = CofreR2(enc([SO_R2]))
    original = r2.put_condicional
    estado = {"injetou": False}

    def put_e_injeta(chave, dados, esperado):
        r = original(chave, dados, esperado)
        if r[0] == "ok" and not estado["injetou"]:
            estado["injetou"] = True
            with b2.lock:
                b2.dados = enc([LEGADO_B2, legado2])
        return r

    r = lic.registrar_licao_com_prova(
        b2.get, b2.put, "problema meio", "causa meio",
        "solucao meio", "regra meio",
        r2_get_etag=r2.get_etag, r2_put_condicional=put_e_injeta)
    assert r["ok"], r
    esperado = {"LC-LEGADO-B2", "LC-LEGADO-2", "LC-SO-R2",
                r["licao"]["id"]}
    assert set(b2.ids()) == esperado and set(r2.ids()) == esperado
    assert legado2 in r2.registros()


if __name__ == "__main__":
    testes = [(n, f) for n, f in sorted(globals().items())
              if n.startswith("test_") and callable(f)]
    for nome, fn in testes:
        fn()
        print("ok", nome)
    print("%d testes passaram" % len(testes))

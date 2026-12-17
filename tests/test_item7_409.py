# -*- coding: utf-8 -*-
"""Item 7 — 409 fail-closed zero retry, só 412 retry (SEM AVAL 16/12).

Bug: zeus_r2_espelho.put_condicional mapeava 412 E 409 para
"conflito" e gravar_cas_etag repetia (relê+rejunta) nos dois.
Correção: 412 -> "conflito" (retry), 409 -> "falha_409"
(fail-closed, retorna na 1ª tentativa, nenhum PUT repetido,
nenhuma releitura). Só mocks/transporte falso: nenhum B2/R2 real.
Rodar: python3 -m pytest tests/test_item7_409.py -q
   ou: python3 tests/test_item7_409.py
"""
import hashlib
import json
import os
import sys
import threading

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "agentes"))
import zeus_memoria_cas as cas  # noqa: E402
import zeus_r2_espelho as esp  # noqa: E402
import zeus_licoes as lic  # noqa: E402

CHAVE = "memoria/licoes.json"
SEED = {"id": "LC-SEED", "problema": "seed"}
A = {"id": "LC-A", "problema": "a"}
B = {"id": "LC-B", "problema": "b"}
CFG = {"account_id": "acc", "access_key": "ak",
       "secret_key": "sk", "bucket": "bk"}


def enc(regs):
    return json.dumps(regs).encode("utf-8")


def _transporte_status(status, capturado):
    def transporte(method, url, headers, dados, timeout):
        capturado.append((method, dict(headers)))
        return status, {}, b""
    return transporte


def test_r2_409_vira_falha_409_um_put_so_e_412_segue_conflito():
    capturado = []
    esp.definir_transporte(_transporte_status(409, capturado))
    try:
        estado, etag = esp.put_condicional(
            CHAVE, enc([A]), '"etag-base"', cfg=CFG)
        assert (estado, etag) == ("falha_409", None), estado
        assert len(capturado) == 1  # put_condicional nunca repete
        assert capturado[0][1]["if-match"] == '"etag-base"'
        # espelhar_put_condicional também devolve falha_409.
        capturado.clear()
        estado, _ = esp.espelhar_put_condicional(
            CHAVE, enc([A]), '"etag-base"',
            getenv=lambda nome: {
                "R2_ACCOUNT_ID": "acc", "R2_ACCESS_KEY_ID": "ak",
                "R2_SECRET_ACCESS_KEY": "sk",
                "R2_BUCKET": "bk"}.get(nome, ""))
        assert estado == "falha_409" and len(capturado) == 1, estado
        # Contraste: 412 continua "conflito" (único retryável).
        capturado.clear()
        esp.definir_transporte(_transporte_status(412, capturado))
        estado, _ = esp.put_condicional(
            CHAVE, enc([A]), '"etag-base"', cfg=CFG)
        assert estado == "conflito" and len(capturado) == 1
    finally:
        esp.definir_transporte(None)
        esp.resetar_config()


def test_gravar_cas_etag_409_zero_retry():
    leituras = {"n": 0}
    puts = {"n": 0}

    def get_etag(chave):
        leituras["n"] += 1
        return enc([SEED]), '"e1"'

    def put_c(chave, dados, esperado):
        puts["n"] += 1
        return "falha_409", None

    r = cas.gravar_cas_etag(get_etag, put_c, CHAVE, [A], tentativas=5)
    assert not r["ok"] and r["erro"] == "falha_409", r
    assert r["tentativas"] == 1 and puts["n"] == 1, (r, puts)
    assert leituras["n"] == 1  # nem releitura de retry


def test_gravar_cas_etag_412_ainda_retry_e_converge():
    estado = {"dados": enc([SEED]), "puts": 0}

    def etag():
        return '"%s"' % hashlib.sha256(estado["dados"]).hexdigest()[:16]

    def get_etag(chave):
        return estado["dados"], etag()

    def put_c(chave, dados, esperado):
        estado["puts"] += 1
        if estado["puts"] == 1:
            return "conflito", None  # 412: relê, rejunta, tenta de novo
        assert esperado == etag()
        estado["dados"] = bytes(dados)
        return "ok", etag()

    r = cas.gravar_cas_etag(get_etag, put_c, CHAVE, [A], tentativas=5)
    assert r["ok"] and r["tentativas"] == 2 and estado["puts"] == 2, r
    assert [x["id"] for x in json.loads(estado["dados"])] == [
        "LC-SEED", "LC-A"]


def test_barreira_409_um_escritor_nao_repete_nem_apaga_o_outro():
    # Dois escritores leem a MESMA base (barreira). B grava ok;
    # o PUT de A recebe 409: A falha fechado com 1 PUT só, sem
    # retry por cima do registro de B.
    loja = {"dados": enc([SEED])}
    lock = threading.Lock()
    puts = {"a": 0, "b": 0}

    def etag():
        return '"%s"' % hashlib.sha256(loja["dados"]).hexdigest()[:16]

    barreira = threading.Barrier(2)
    resultados = {}

    def escritor(nome, reg, forca_409):
        bruto, et = loja["dados"], etag()
        barreira.wait(timeout=10)
        primeiro = {"v": True}

        def get_etag(chave):
            if primeiro["v"]:
                return bruto, et
            with lock:
                return loja["dados"], etag()

        def put_c(chave, dados, esperado):
            primeiro["v"] = False
            with lock:
                puts[nome] += 1
                if forca_409:
                    return "falha_409", None
                if esperado != etag():
                    return "conflito", None
                loja["dados"] = bytes(dados)
                return "ok", etag()

        resultados[nome] = cas.gravar_cas_etag(
            get_etag, put_c, CHAVE, [reg], tentativas=5)

    ts = [threading.Thread(target=escritor, args=("a", A, True)),
          threading.Thread(target=escritor, args=("b", B, False))]
    for t in ts:
        t.start()
    for t in ts:
        t.join(timeout=20)
    assert resultados["b"]["ok"], resultados
    ra = resultados["a"]
    assert not ra["ok"] and ra["erro"] == "falha_409", ra
    assert puts["a"] == 1, puts  # zero retry do 409
    ids = [x["id"] for x in json.loads(loja["dados"])]
    assert "LC-B" in ids and "LC-SEED" in ids and "LC-A" not in ids, ids


def test_registrar_licao_409_r2_zero_puts_b2_e_um_put_r2():
    # 409 no R2: registrar falha fechado, B2 não recebe put e o
    # R2 recebe exatamente 1 (sem rodada de retry em zeus_licoes).
    b2 = {"dados": enc([SEED]), "puts": 0}
    r2_puts = {"n": 0}

    def b2_get(chave):
        return b2["dados"]

    def b2_put(chave, dados):
        b2["puts"] += 1
        b2["dados"] = bytes(dados)

    def r2_get_etag(chave):
        return enc([SEED]), '"e1"'

    def r2_put_c(chave, dados, esperado):
        r2_puts["n"] += 1
        return "falha_409", None

    r = lic.registrar_licao_com_prova(
        b2_get, b2_put, "problema 409", "causa 409", "solucao 409",
        "regra 409", r2_get_etag=r2_get_etag,
        r2_put_condicional=r2_put_c)
    assert not r["ok"] and "falha_409" in r["erro"], r
    assert r2_puts["n"] == 1 and b2["puts"] == 0, (r2_puts, b2)
    assert json.loads(b2["dados"]) == [SEED]


if __name__ == "__main__":
    testes = [(n, f) for n, f in sorted(globals().items())
              if n.startswith("test_") and callable(f)]
    for nome, fn in testes:
        fn()
        print("ok", nome)
    print("%d testes passaram" % len(testes))

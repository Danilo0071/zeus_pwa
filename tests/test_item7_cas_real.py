# -*- coding: utf-8 -*-
"""Item 7 CAS real — barreira, If-Match assinado, sem R2 fail-closed.

Só mocks/transporte falso em memória: nenhum B2/R2 real, nenhuma
gravação em memoria/licoes.json de produção.
Rodar: python3 -m pytest tests/test_item7_cas_real.py -q
   ou: python3 tests/test_item7_cas_real.py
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


def enc(regs):
    return json.dumps(regs).encode("utf-8")


class CofreCondicional:
    """Loja com ETag + If-Match de verdade (412 se base mudou)."""

    def __init__(self, inicial=None):
        self.dados = inicial
        self.lock = threading.Lock()
        self.puts_ok = 0
        self.conflitos = 0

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

    def registros(self):
        return json.loads(self.dados.decode("utf-8"))


def test_barreira_dois_escritores_mesma_base_ambos_ficam():
    cofre = CofreCondicional(enc([SEED]))
    barreira = threading.Barrier(2)
    resultados = {}

    def escritor(nome, reg):
        # Os dois leem a MESMA base antes de qualquer PUT.
        bruto, etag = cofre.get_etag(CHAVE)
        barreira.wait(timeout=10)
        # gravar_cas_etag relê; p/ forçar a colisão real, o 1º PUT
        # de cada um parte do etag da base comum via wrapper:
        estado = {"primeiro": True}

        def get_etag(chave):
            if estado["primeiro"]:
                return bruto, etag
            return cofre.get_etag(chave)

        def put_c(chave, dados, esperado):
            r = cofre.put_condicional(chave, dados, esperado)
            estado["primeiro"] = False
            return r

        resultados[nome] = cas.gravar_cas_etag(
            get_etag, put_c, CHAVE, [reg])

    ts = [threading.Thread(target=escritor, args=("a", A)),
          threading.Thread(target=escritor, args=("b", B))]
    for t in ts:
        t.start()
    for t in ts:
        t.join(timeout=20)
    assert all(r["ok"] for r in resultados.values()), resultados
    ids = [r["id"] for r in cofre.registros()]
    assert ids[0] == "LC-SEED" and set(ids) == {"LC-SEED", "LC-A", "LC-B"}
    assert cofre.conflitos >= 1  # colisão real aconteceu e convergiu


def test_ausente_if_none_match_e_sem_etag_fail_closed():
    cofre = CofreCondicional(None)
    r = cas.gravar_cas_etag(cofre.get_etag, cofre.put_condicional,
                            CHAVE, [A])
    assert r["ok"] and cofre.registros() == [A]

    def get_sem_etag(chave):
        return enc([SEED]), None  # existe, mas sem ETag

    puts = {"n": 0}

    def put_c(chave, dados, esperado):
        puts["n"] += 1
        return "ok", '"x"'

    r = cas.gravar_cas_etag(get_sem_etag, put_c, CHAVE, [B])
    assert not r["ok"] and r["erro"] == "sem_etag" and puts["n"] == 0


def test_ilegivel_r2_nenhum_put():
    def get_etag(chave):
        return b"{quebrado", '"e1"'

    puts = {"n": 0}

    def put_c(chave, dados, esperado):
        puts["n"] += 1
        return "ok", '"e2"'

    r = cas.gravar_cas_etag(get_etag, put_c, CHAVE, [A])
    assert not r["ok"] and r["erro"] == "ilegivel" and puts["n"] == 0


def test_r2_if_match_assinado_e_412_vira_conflito():
    capturado = {}

    def transporte(method, url, headers, dados, timeout):
        capturado.update(method=method, headers=dict(headers))
        return 412, {}, b""

    cfg = {"account_id": "acc", "access_key": "ak",
           "secret_key": "sk", "bucket": "bk"}
    esp.definir_transporte(transporte)
    try:
        estado, etag = esp.put_condicional(
            CHAVE, enc([A]), '"etag-base"', cfg=cfg)
        assert (estado, etag) == ("conflito", None)
        h = capturado["headers"]
        assert h["if-match"] == '"etag-base"'
        # If-Match dentro dos SignedHeaders (assinado, não solto).
        assert "if-match" in h["Authorization"].split(
            "SignedHeaders=")[1].split(",")[0]
        estado, _ = esp.put_condicional(CHAVE, enc([A]), None, cfg=cfg)
        assert estado == "conflito"
        assert capturado["headers"]["if-none-match"] == "*"
        # Sem config: falha, transporte nem é chamado de novo.
        capturado.clear()
        estado, _ = esp.espelhar_put_condicional(
            CHAVE, enc([A]), '"e"', getenv=lambda nome: "")
        assert estado == "falha" and not capturado
    finally:
        esp.definir_transporte(None)
        esp.resetar_config()


def test_409_nao_e_conflito_falha_fechado_sem_retry():
    """Muse/Toqi 16/12: só 412 é conflito de gravação; 409 falha
    fechado e NÃO gera retry no CAS por ETag."""
    chamadas = {"n": 0}

    def transporte(method, url, headers, dados, timeout):
        chamadas["n"] += 1
        return 409, {}, b""

    cfg = {"account_id": "acc", "access_key": "ak",
           "secret_key": "sk", "bucket": "bk"}
    esp.definir_transporte(transporte)
    try:
        estado, etag = esp.put_condicional(
            CHAVE, enc([A]), '"etag-base"', cfg=cfg)
        assert (estado, etag) == ("falha_409", None)
    finally:
        esp.definir_transporte(None)
        esp.resetar_config()

    # no gravar_cas_etag: 409 vira erro, sem segunda tentativa
    def get_etag(chave):
        return b"[]", '"e0"'

    tentativas = {"n": 0}

    def put_409(chave, dados, esperado):
        tentativas["n"] += 1
        return "falha", None

    r = cas.gravar_cas_etag(get_etag, put_409, CHAVE, [A])
    assert not r["ok"] and r["erro"] == "gravacao_falhou"
    assert tentativas["n"] == 1

    # contraste: 412 conflita e realmente tenta de novo
    tentativas["n"] = 0

    def put_412_uma_vez(chave, dados, esperado):
        tentativas["n"] += 1
        if tentativas["n"] == 1:
            return "conflito", None
        return "ok", '"e1"'

    r = cas.gravar_cas_etag(get_etag, put_412_uma_vez, CHAVE, [A])
    assert r["ok"] and r["gravou"] and tentativas["n"] == 2


def _b2_mock(inicial=None):
    estado = {"dados": inicial, "puts": 0}

    def b2_get(chave):
        return estado["dados"]

    def b2_put(chave, dados):
        estado["puts"] += 1
        estado["dados"] = bytes(dados)

    return estado, b2_get, b2_put


def test_sem_r2_fail_closed_zero_gravacao():
    estado, b2_get, b2_put = _b2_mock(enc([SEED]))
    r = lic.registrar_licao_com_prova(
        b2_get, b2_put, "problema x", "causa x", "solucao x",
        "regra x")
    assert not r["ok"] and "sem R2" in r["erro"]
    assert estado["puts"] == 0
    assert json.loads(estado["dados"]) == [SEED]


def test_segundo_put_removido_registro_so_r2_preservado():
    # R2 tem registro que o B2 não tem; blob-copy antigo apagava.
    so_r2 = {"id": "LC-SO-R2", "problema": "p", "causa_raiz": "c",
             "solucao_aplicada": "s", "regra_preventiva": "r",
             "data": "2026-12-16", "origem": "", "resultado": "aplicada"}
    cofre = CofreCondicional(enc([so_r2]))
    estado, b2_get, b2_put = _b2_mock(enc([SEED]))
    r = lic.registrar_licao_com_prova(
        b2_get, b2_put, "problema novo", "causa nova", "solucao nova",
        "regra nova", r2_get_etag=cofre.get_etag,
        r2_put_condicional=cofre.put_condicional)
    assert r["ok"] and r["fonte_releitura"] == "r2", r
    ids_r2 = [x["id"] for x in cofre.registros()]
    assert ids_r2[0] == "LC-SO-R2" and r["licao"]["id"] in ids_r2


def test_preflight_r2_ilegivel_zero_puts_b2():
    # R2 ilegível: preflight barra ANTES de registrar_licao;
    # B2 não recebe put nenhum e o R2 também não.
    estado, b2_get, b2_put = _b2_mock(enc([SEED]))
    puts_r2 = {"n": 0}

    def get_etag(chave):
        return b"{quebrado", '"e1"'

    def put_c(chave, dados, esperado):
        puts_r2["n"] += 1
        return "ok", '"e2"'

    r = lic.registrar_licao_com_prova(
        b2_get, b2_put, "problema y", "causa y", "solucao y",
        "regra y", r2_get_etag=get_etag, r2_put_condicional=put_c)
    assert not r["ok"] and "preflight R2" in r["erro"], r
    assert estado["puts"] == 0 and puts_r2["n"] == 0
    assert json.loads(estado["dados"]) == [SEED]


def test_preflight_r2_teto_ou_falha_zero_puts_b2():
    # Adaptador real levanta em teto/erro/nao_configurado.
    estado, b2_get, b2_put = _b2_mock(enc([SEED]))

    def get_etag(chave):
        raise RuntimeError("leitura R2 CAS falhou (teto)")

    def put_c(chave, dados, esperado):
        raise AssertionError("put nao devia ser chamado")

    r = lic.registrar_licao_com_prova(
        b2_get, b2_put, "problema z", "causa z", "solucao z",
        "regra z", r2_get_etag=get_etag, r2_put_condicional=put_c)
    assert not r["ok"] and "preflight R2" in r["erro"], r
    assert estado["puts"] == 0
    assert json.loads(estado["dados"]) == [SEED]


if __name__ == "__main__":
    testes = [(n, f) for n, f in sorted(globals().items())
              if n.startswith("test_") and callable(f)]
    for nome, fn in testes:
        fn()
        print("ok", nome)
    print("%d testes passaram" % len(testes))
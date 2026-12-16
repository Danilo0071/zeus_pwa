"""Offline end-to-end tests for opt-in authoritative R2 lesson CAS."""
import hashlib
import hmac
import json
import os
import re
import sys
import threading
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "agentes"))
import zeus_licoes as zl
import zeus_r2_espelho as r2
from zeus_r2_cas import (CASConflict, CASContractError, KEY_LICOES,
                         R2LicoesCASStore, update_json_list_cas)


CFG_ENV = {
    r2.R2_ENV_ACCOUNT: "acct-test", r2.R2_ENV_ACCESS: "AKIATEST",
    r2.R2_ENV_SECRET: "secret-test-only", r2.R2_ENV_BUCKET: "bucket-test",
}
SEED = {"id": "LC-SEED", "problema": "seed", "causa_raiz": "cause",
        "solucao_aplicada": "seed fix", "regra_preventiva": "seed rule",
        "data": "2026-12-16", "origem": "test", "resultado": "aplicada"}


class ConditionalR2:
    """Offline S3-like server: atomic If-Match/If-None-Match semantics."""
    def __init__(self, body=None, synchronize_reads=False):
        self.body = body
        self.version = 0 if body is not None else 0
        self.lock = threading.Lock()
        self.reads = 0
        self.barrier = threading.Barrier(2) if synchronize_reads else None
        self.requests = []

    def __call__(self, method, url, headers, body, timeout):
        key = url.rsplit("/", 1)[-1]
        assert key == "licoes.json"
        self.requests.append((method, dict(headers), body))
        if method == "GET":
            with self.lock:
                self.reads += 1
                hold = self.barrier is not None and self.reads <= 2
                data, version = self.body, self.version
            if hold:
                self.barrier.wait(timeout=4)
            if data is None:
                return 404, {}, b""
            return 200, {"ETag": '"v%d"' % version}, data
        if method == "PUT":
            with self.lock:
                if self.body is None:
                    accepted = headers.get("If-None-Match") == "*" and "If-Match" not in headers
                else:
                    accepted = (headers.get("If-Match") == '"v%d"' % self.version
                                and "If-None-Match" not in headers)
                if not accepted:
                    return 412, {}, b""
                self.body = bytes(body or b"")
                self.version += 1
                return 200, {"ETag": '"v%d"' % self.version}, b""
        raise AssertionError("unexpected method " + method)


def _getenv(name):
    return CFG_ENV.get(name)


def _register(store, label, **extra):
    return zl.registrar_licao(
        None, None, "problema " + label, "causa " + label,
        "solucao " + label, "regra " + label, origem="teste-item7",
        r2_cas_store=store, **extra)


def test_sigv4_assina_condicao_e_digest_confere():
    body = b"payload"
    url = "https://acct-test.r2.cloudflarestorage.com/bucket-test/k"
    cond = {"If-Match": '"version-1"'}
    now = (2026, 12, 16, 12, 0, 0, 1, 350, 0)
    headers, _ = r2._assinar("PUT", url, {
        "account_id": "acct-test", "access_key": "AKIATEST",
        "secret_key": "secret-test-only", "bucket": "bucket-test"},
        corpo=body, headers_extra=cond, agora=now)
    auth = headers["Authorization"]
    assert "SignedHeaders=host;if-match;x-amz-content-sha256;x-amz-date" in auth
    signature = re.search(r"Signature=([0-9a-f]{64})$", auth).group(1)
    stamp, amz_date = "20261216", "20261216T120000Z"
    payload_hash = hashlib.sha256(body).hexdigest()
    canonical_headers = (
        "host:acct-test.r2.cloudflarestorage.com\n"
        'if-match:"version-1"\n'
        "x-amz-content-sha256:%s\n" % payload_hash
    ) + "x-amz-date:%s\n" % amz_date
    canonical = "\n".join((
        "PUT", "/bucket-test/k", "", canonical_headers,
        "host;if-match;x-amz-content-sha256;x-amz-date", payload_hash))
    scope = stamp + "/auto/s3/aws4_request"
    to_sign = "\n".join((
        "AWS4-HMAC-SHA256", amz_date, scope,
        hashlib.sha256(canonical.encode()).hexdigest()))
    def mac(key, msg):
        return hmac.new(key, msg.encode(), hashlib.sha256).digest()
    key = mac(("AWS4" + "secret-test-only").encode(), stamp)
    key = mac(key, "auto")
    key = mac(key, "s3")
    key = mac(key, "aws4_request")
    expected = hmac.new(key, to_sign.encode(), hashlib.sha256).hexdigest()
    assert signature == expected


def test_registro_real_concorrente_releitura_e_conditional_put():
    server = ConditionalR2(json.dumps([SEED]).encode(), synchronize_reads=True)
    old_transport = r2._TRANSPORTE
    old_cfg = dict(r2._CONFIG_CACHE)
    old_gate, old_usage = r2._bloqueado_por_teto, r2._uso_registrar
    r2._TRANSPORTE = server
    r2._CONFIG_CACHE.update(cfg=None, lido=False)
    r2._bloqueado_por_teto = lambda _log=None: False
    r2._uso_registrar = lambda *args, **kwargs: None
    try:
        store_a, store_b = R2LicoesCASStore(_getenv), R2LicoesCASStore(_getenv)
        with ThreadPoolExecutor(max_workers=2) as pool:
            fa = pool.submit(_register, store_a, "A")
            fb = pool.submit(_register, store_b, "B")
            a, b = fa.result(timeout=8), fb.result(timeout=8)
        assert a is not None and b is not None
        rows = json.loads(server.body.decode())
        ids = [row["id"] for row in rows]
        assert len(ids) == len(set(ids)) == 3
        assert {SEED["id"], a["id"], b["id"]} == set(ids)
        puts = [r for r in server.requests if r[0] == "PUT"]
        # One initial conflict is retried from the newer R2 version.
        assert len(puts) == 3
        assert sum(1 for _, h, _ in puts if h.get("If-Match")) == 3
        assert sum(1 for _, h, _ in puts if h.get("If-None-Match")) == 0
        assert any("if-match" in h["Authorization"].split("SignedHeaders=")[1].split(",")[0]
                   for _, h, _ in puts)
    finally:
        r2._TRANSPORTE = old_transport
        r2._CONFIG_CACHE.update(old_cfg)
        r2._bloqueado_por_teto, r2._uso_registrar = old_gate, old_usage


def test_create_missing_uses_if_none_match_only():
    server = ConditionalR2()
    old_transport, old_cfg = r2._TRANSPORTE, dict(r2._CONFIG_CACHE)
    old_gate, old_usage = r2._bloqueado_por_teto, r2._uso_registrar
    r2._TRANSPORTE = server
    r2._CONFIG_CACHE.update(cfg=None, lido=False)
    r2._bloqueado_por_teto = lambda _log=None: False
    r2._uso_registrar = lambda *args, **kwargs: None
    try:
        saved = _register(R2LicoesCASStore(_getenv), "first")
        assert saved is not None
        puts = [r for r in server.requests if r[0] == "PUT"]
        assert len(puts) == 1 and puts[0][1].get("If-None-Match") == "*"
        assert "If-Match" not in puts[0][1]
    finally:
        r2._TRANSPORTE = old_transport
        r2._CONFIG_CACHE.update(old_cfg)
        r2._bloqueado_por_teto, r2._uso_registrar = old_gate, old_usage


def test_get_error_never_becomes_absence_and_never_puts():
    class ErrorTransport:
        def __call__(self, method, url, headers, body, timeout):
            return 403, {}, b""
    old_transport, old_cfg = r2._TRANSPORTE, dict(r2._CONFIG_CACHE)
    old_gate, old_usage = r2._bloqueado_por_teto, r2._uso_registrar
    r2._TRANSPORTE = ErrorTransport()
    r2._CONFIG_CACHE.update(cfg=None, lido=False)
    r2._bloqueado_por_teto = lambda _log=None: False
    r2._uso_registrar = lambda *args, **kwargs: None
    try:
        assert _register(R2LicoesCASStore(_getenv), "x") is None
    finally:
        r2._TRANSPORTE = old_transport
        r2._CONFIG_CACHE.update(old_cfg)
        r2._bloqueado_por_teto, r2._uso_registrar = old_gate, old_usage


def test_corrupt_data_fails_closed_and_b2_is_never_fallback():
    class CorruptStore:
        def __init__(self): self.puts = 0
        def read_versioned(self, key): return b"{bad", '"v1"'
        def put_if_revision(self, key, body, expected): self.puts += 1
    store = CorruptStore()
    b2_calls = []
    assert zl.registrar_licao(lambda k: None,
        lambda k, b: b2_calls.append((k, b)), "p", "c", "s", "r",
        r2_cas_store=store) is None
    assert store.puts == 0 and b2_calls == []


def test_missing_or_weak_etag_refuses_write():
    for etag in (None, 'W/"weak"', '""'):
        class ETagTransport:
            puts = 0
            def __call__(self, method, url, headers, body, timeout):
                if method == "GET": return 200, ({"ETag": etag} if etag else {}), b"[]"
                self.puts += 1
                return 200, {}, b""
        transport = ETagTransport()
        old_transport, old_cfg = r2._TRANSPORTE, dict(r2._CONFIG_CACHE)
        old_gate, old_usage = r2._bloqueado_por_teto, r2._uso_registrar
        r2._TRANSPORTE = transport
        r2._CONFIG_CACHE.update(cfg=None, lido=False)
        r2._bloqueado_por_teto = lambda _log=None: False
        r2._uso_registrar = lambda *args, **kwargs: None
        try:
            try:
                R2LicoesCASStore(_getenv).read_versioned(KEY_LICOES)
            except CASContractError:
                pass
            else:
                raise AssertionError("invalid version must fail closed")
            assert transport.puts == 0
        finally:
            r2._TRANSPORTE = old_transport
            r2._CONFIG_CACHE.update(old_cfg)
            r2._bloqueado_por_teto, r2._uso_registrar = old_gate, old_usage


def test_ambiguous_put_error_is_not_retried_and_never_unconditional():
    class LostResponse:
        def __init__(self): self.puts = 0
        def read_versioned(self, key): return b"[]", '"v1"'
        def put_if_revision(self, key, body, expected):
            self.puts += 1
            raise CASContractError("response lost")
    store = LostResponse()
    try:
        update_json_list_cas(store, KEY_LICOES, lambda rows: rows + [SEED])
    except CASContractError:
        pass
    else:
        raise AssertionError("ambiguous write must not be success")
    assert store.puts == 1


def test_retry_only_explicit_cas_conflict_and_bounded():
    class ConflictOnce:
        def __init__(self): self.reads = self.writes = 0
        def read_versioned(self, key):
            self.reads += 1
            return b"[]", '"v%d"' % self.reads
        def put_if_revision(self, key, body, expected):
            self.writes += 1
            if self.writes == 1: raise CASConflict("412")
    store = ConflictOnce()
    update_json_list_cas(store, KEY_LICOES, lambda rows: rows + [SEED], max_attempts=2)
    assert store.reads == 2 and store.writes == 2


def test_no_credentials_or_wrong_key_fail_closed():
    store = R2LicoesCASStore(lambda _name: None)
    try:
        store.read_versioned(KEY_LICOES)
    except CASContractError:
        pass
    else:
        raise AssertionError("missing credentials must fail closed")
    try:
        store.read_versioned("memoria/other.json")
    except CASContractError:
        pass
    else:
        raise AssertionError("adapter must be restricted to canonical lessons key")

# -*- coding: utf-8 -*-
"""Item 7: concurrent canonical B2 memory writes, entirely offline."""
import json
import os
import sys
import threading
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "agentes"))
import zeus_licoes as zl
from zeus_b2_cas import CASConflict

KEY = zl.CHAVE_LICOES
SEED = {"id": "LC-SEED", "problema": "seed", "causa_raiz": "cause",
        "solucao_aplicada": "seed", "regra_preventiva": "seed", "data": "2026-12-16",
        "origem": "test", "resultado": "aplicada"}


class FakeCAS:
    """Storage fake with atomic revision-checked replace/create semantics."""
    def __init__(self, body=None, synchronized_first_reads=False):
        self.body = body
        self.revision = 0 if body is not None else None
        self.puts = 0
        self.lock = threading.Lock()
        self.reads = 0
        self.barrier = threading.Barrier(2) if synchronized_first_reads else None

    def read_versioned(self, key):
        assert key == KEY
        with self.lock:
            self.reads += 1
            first_pair = self.reads <= 2
            body, revision = self.body, self.revision
        if first_pair and self.barrier:
            self.barrier.wait(timeout=3)
        return body, revision

    def put_if_revision(self, key, body, expected_revision):
        assert key == KEY
        with self.lock:
            if expected_revision != self.revision:
                raise CASConflict("stale revision")
            self.revision = 0 if self.revision is None else self.revision + 1
            self.body = bytes(body)
            self.puts += 1

    def entries(self):
        return json.loads(self.body.decode("utf-8"))


def register(store, label):
    return zl.registrar_licao(
        None, None, "problema " + label, "causa " + label,
        "solucao " + label, "regra " + label, origem="teste-item7",
        b2_cas_store=store)


def test_concorrencia_end_to_end_preserva_escritores():
    store = FakeCAS(json.dumps([SEED]).encode(), synchronized_first_reads=True)
    with ThreadPoolExecutor(max_workers=2) as pool:
        a = pool.submit(register, store, "A")
        b = pool.submit(register, store, "B")
        assert a.result(timeout=5) is not None
        assert b.result(timeout=5) is not None
    rows = store.entries()
    ids = [row["id"] for row in rows]
    assert len(ids) == len(set(ids)) == 3
    assert SEED["id"] in ids and store.puts == 2


def test_b2_get_put_legados_falham_fechado():
    calls = []
    result = zl.registrar_licao(lambda _key: None,
        lambda key, body: calls.append((key, body)), "p", "c", "s", "r")
    assert result is None and calls == []


def test_corrupt_json_never_writes():
    store = FakeCAS(b"{broken")
    assert register(store, "x") is None
    assert store.puts == 0 and store.body == b"{broken"


def test_invalid_shape_never_writes():
    for body in (b"123", b"\"text\"", b"[1]", b""):
        store = FakeCAS(body)
        assert register(store, "x") is None
        assert store.puts == 0 and store.body == body


def test_absent_key_uses_atomic_create_only():
    store = FakeCAS()
    saved = register(store, "first")
    assert saved is not None
    assert store.puts == 1 and [x["id"] for x in store.entries()] == [saved["id"]]


def test_local_corrupt_file_remains_unchanged(tmp_path):
    path = tmp_path / "licoes.json"
    path.write_bytes(b"{broken")
    assert zl.registrar_licao(None, None, "p", "c", "s", "r",
                              caminho_local=str(path)) is None
    assert path.read_bytes() == b"{broken"


def test_generic_b2_write_paths_block_canonical_key():
    import ast
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    for filename, function_name in (("bot_telegram_loop.py", "_b2_salvar_b2"),
                                   ("app.py", "b2_salvar")):
        source = open(os.path.join(root, filename), encoding="utf-8").read()
        tree = ast.parse(source)
        fn = next(n for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
                  and n.name == function_name)
        segment = ast.get_source_segment(source, fn)
        assert '"memoria/licoes.json"' in segment
        assert "return False" in segment

"""Deterministic offline tests for the item-7 CAS candidate."""
import json
import threading
import unittest

from memory_cas import (
    PreconditionFailed,
    StoreContractError,
    append_fact,
    update_json_list,
)


class FakeCASStore:
    """Fake remote store: compare-and-swap is atomic under one lock."""
    def __init__(self, initial=None, etag='"e1"', sync_first_two_reads=False):
        self.body = initial
        self.etag = etag if initial is not None else None
        self.version = 1 if initial is not None else 0
        self.lock = threading.Lock()
        self.read_count = 0
        self.barrier = threading.Barrier(2) if sync_first_two_reads else None
        self.writes = 0

    def read_versioned(self, key):
        with self.lock:
            self.read_count += 1
            wait = self.barrier is not None and self.read_count <= 2
            body, etag = self.body, self.etag
        if wait:
            self.barrier.wait(timeout=2)
        return body, etag

    def put_if_match(self, key, body, expected_etag):
        with self.lock:
            if self.etag != expected_etag:
                raise PreconditionFailed("stale ETag")
            self.version += 1
            self.body = body
            self.etag = f'"e{self.version}"'
            self.writes += 1


class AlwaysConflictStore(FakeCASStore):
    def put_if_match(self, key, body, expected_etag):
        raise PreconditionFailed("synthetic contention")


class MissingETagStore(FakeCASStore):
    def read_versioned(self, key):
        return self.body, None


class TransportFailureStore(FakeCASStore):
    def put_if_match(self, key, body, expected_etag):
        raise OSError("synthetic timeout before commit")


class MemoryCASTests(unittest.TestCase):
    def test_two_concurrent_appends_recompute_after_conflict(self):
        store = FakeCASStore(b"[]", sync_first_two_reads=True)
        errors = []
        facts = [{"p": "A", "r": "1"}, {"p": "B", "r": "2"}]

        def writer(fact):
            try:
                append_fact(store, "memoria/fatos.json", fact)
            except Exception as exc:  # captured so thread failures fail the test
                errors.append(exc)

        threads = [threading.Thread(target=writer, args=(fact,)) for fact in facts]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=3)

        self.assertFalse(any(thread.is_alive() for thread in threads), "writer deadlocked")
        self.assertEqual(errors, [])
        saved = json.loads(store.body)
        self.assertEqual({item["p"] for item in saved}, {item["p"] for item in facts})
        self.assertEqual(store.writes, 2)

    def test_concurrent_create_uses_absence_precondition(self):
        store = FakeCASStore(None, sync_first_two_reads=True)
        errors = []
        facts = [{"p": "A", "r": "1"}, {"p": "B", "r": "2"}]

        def writer(fact):
            try:
                append_fact(store, "memoria/fatos.json", fact)
            except Exception as exc:
                errors.append(exc)

        threads = [threading.Thread(target=writer, args=(fact,)) for fact in facts]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=3)

        self.assertFalse(any(thread.is_alive() for thread in threads), "writer deadlocked")
        self.assertEqual(errors, [])
        self.assertEqual(len(json.loads(store.body)), 2)
        self.assertEqual(store.writes, 2)

    def test_corrupt_json_fails_without_writing(self):
        store = FakeCASStore(b"not-json")
        with self.assertRaises(json.JSONDecodeError):
            append_fact(store, "memoria/fatos.json", {"p": "x", "r": "y"})
        self.assertEqual(store.writes, 0)
        self.assertEqual(store.body, b"not-json")

    def test_existing_object_without_etag_fails_closed(self):
        store = MissingETagStore(b"[]")
        with self.assertRaises(StoreContractError):
            append_fact(store, "memoria/fatos.json", {"p": "x", "r": "y"})
        self.assertEqual(store.writes, 0)

    def test_weak_or_invalid_etag_rejected_without_write(self):
        for etag in ('W/"v1"', 'v1', '"v1"\nmalicious', '"a"b"', ''):
            with self.subTest(etag=etag):
                store = FakeCASStore(b'[]', etag=etag)
                with self.assertRaises(StoreContractError):
                    append_fact(store, 'memoria/fatos.json', {'p': 'x'})
                self.assertEqual(store.writes, 0)

    def test_bounded_conflict_does_not_fall_back_to_put(self):
        store = AlwaysConflictStore(b"[]")
        with self.assertRaises(PreconditionFailed):
            update_json_list(store, "memoria/fatos.json", lambda rows: rows + [{"p": "x"}], max_attempts=3)
        self.assertEqual(store.writes, 0)

    def test_transport_error_is_not_retried_as_unconditional_write(self):
        store = TransportFailureStore(b"[]")
        with self.assertRaises(OSError):
            append_fact(store, "memoria/fatos.json", {"p": "x", "r": "y"})
        self.assertEqual(store.writes, 0)
        self.assertEqual(store.body, b"[]")


if __name__ == "__main__":
    unittest.main(verbosity=2)

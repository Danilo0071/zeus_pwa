"""Offline candidate for CAS-protected JSON-list updates.

Production adapters must implement read_versioned() against the canonical
remote store and put_if_match() as one atomic conditional PUT. There is
intentionally no unconditional-write fallback in this module.
"""
from __future__ import annotations

import json
from typing import Any, Callable, Protocol


class PreconditionFailed(RuntimeError):
    """The object changed between read and conditional write (HTTP 412)."""


class StoreContractError(RuntimeError):
    """The store did not provide a safe version token / CAS contract."""


class VersionedObjectStore(Protocol):
    def read_versioned(self, key: str) -> tuple[bytes | None, str | None]:
        """Return (body, strong_etag); (None, None) means truly absent.

        Transport/auth/server failures must raise, not masquerade as absence.
        """

    def put_if_match(self, key: str, body: bytes, expected_etag: str | None) -> None:
        """Atomically replace iff ETag matches, or create iff absent.

        expected_etag=None must map to If-None-Match: *. Never emulate this
        method with HEAD/GET followed by an ordinary PUT.
        """


def update_json_list(
    store: VersionedObjectStore,
    key: str,
    transform: Callable[[list[dict[str, Any]]], list[dict[str, Any]]],
    *,
    max_attempts: int = 5,
) -> list[dict[str, Any]]:
    """Read/transform/CAS; on 412 reload and recompute, bounded, fail-closed."""
    if max_attempts < 1:
        raise ValueError("max_attempts must be >= 1")

    for _attempt in range(max_attempts):
        body, etag = store.read_versioned(key)
        if body is None:
            if etag is not None:
                raise StoreContractError("absent object returned an ETag")
            current: list[dict[str, Any]] = []
        else:
            if (not isinstance(etag, str) or len(etag) < 2
                    or not etag.startswith('"') or not etag.endswith('"')
                    or '"' in etag[1:-1] or '\n' in etag or '\r' in etag):
                raise StoreContractError("existing object has no valid quoted strong ETag")
            decoded = json.loads(body.decode("utf-8"))
            if not isinstance(decoded, list) or any(not isinstance(x, dict) for x in decoded):
                raise StoreContractError("memory object is not a JSON list of objects")
            current = decoded

        # The transform is rerun after a conflict, against the fresh state.
        updated = transform([dict(item) for item in current])
        if not isinstance(updated, list) or any(not isinstance(x, dict) for x in updated):
            raise StoreContractError("transform must return a list of objects")
        payload = json.dumps(updated, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        try:
            store.put_if_match(key, payload, etag)
            return updated
        except PreconditionFailed:
            continue

    raise PreconditionFailed(f"CAS contention exceeded {max_attempts} attempts; no overwrite performed")


def append_fact(store: VersionedObjectStore, key: str, fact: dict[str, Any], *, max_facts: int = 500):
    """Append one fact while retaining the existing list schema/tail limit."""
    if max_facts < 1:
        raise ValueError("max_facts must be >= 1")

    def append(current):
        return (current + [dict(fact)])[-max_facts:]

    return update_json_list(store, key, append)

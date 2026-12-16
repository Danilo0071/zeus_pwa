"""Fail-closed CAS helpers for canonical B2-backed JSON memory.

This module defines a storage contract; it does NOT pretend that B2's
ordinary b2_upload_file operation is conditional. A production adapter must
provide a genuinely atomic compare-and-swap (including create-if-absent).
Without one, callers must not write.
"""
from __future__ import annotations

import json
from typing import Any, Callable, Protocol


class CASConflict(RuntimeError):
    """The expected revision changed before the atomic write."""


class CASContractError(RuntimeError):
    """The backend returned ambiguous or malformed versioned data."""


class VersionedCASStore(Protocol):
    def read_versioned(self, key: str) -> tuple[bytes | None, object | None]:
        """Return (body, opaque_revision), or (None, None) if truly absent.

        Read/transport/auth errors must raise, never be reported as absence.
        """

    def put_if_revision(self, key: str, body: bytes,
                        expected_revision: object | None) -> None:
        """Atomically replace iff revision matches; None means create-only.

        A stale revision MUST raise CASConflict. Never emulate with a
        separate read/list followed by ordinary upload.
        """


def update_json_list_cas(
    store: VersionedCASStore,
    key: str,
    transform: Callable[[list[dict[str, Any]]], list[dict[str, Any]]],
    *,
    max_attempts: int = 5,
) -> list[dict[str, Any]]:
    """Read/transform/atomic-CAS, reloading after conflicts only.

    Corrupt/unknown data, invalid revisions, backend errors and exhausted
    contention all fail closed. No unconditional-write fallback exists.
    """
    if max_attempts < 1:
        raise ValueError("max_attempts must be >= 1")
    for _attempt in range(max_attempts):
        body, revision = store.read_versioned(key)
        if body is None:
            if revision is not None:
                raise CASContractError("absent object returned a revision")
            current: list[dict[str, Any]] = []
        else:
            if revision is None:
                raise CASContractError("existing object has no revision")
            try:
                decoded = json.loads(body.decode("utf-8"))
            except Exception as exc:
                raise CASContractError("existing object is not valid UTF-8 JSON") from exc
            if not isinstance(decoded, list) or any(
                    not isinstance(item, dict) for item in decoded):
                raise CASContractError("memory object is not a JSON list of objects")
            current = decoded

        # Must be pure: CAS conflicts rerun the transform against fresh data.
        updated = transform([dict(item) for item in current])
        if not isinstance(updated, list) or any(
                not isinstance(item, dict) for item in updated):
            raise CASContractError("transform must return a list of objects")
        payload = json.dumps(updated, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        try:
            store.put_if_revision(key, payload, revision)
            return updated
        except CASConflict:
            continue
    raise CASConflict("CAS contention exceeded %d attempts" % max_attempts)

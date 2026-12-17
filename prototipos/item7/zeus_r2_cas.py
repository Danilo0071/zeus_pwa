"""R2-backed atomic CAS for Zeus lessons; opt-in and fail closed.

Uses the S3 conditional PUT contract (If-Match / If-None-Match) exposed by
Cloudflare R2. The R2 object is authoritative only for callers that inject
this store into registrar_licao. No B2 write is attempted: B2's current
ordinary upload path cannot preserve the same cross-writer ordering safely.
"""
from __future__ import annotations

import json
from typing import Any, Callable, Protocol

KEY_LICOES = "memoria/licoes.json"


class CASConflict(RuntimeError):
    """R2 rejected a stale revision (HTTP 412)."""


class CASContractError(RuntimeError):
    """Invalid/malformed versioned data or an ambiguous backend response."""


class VersionedCASStore(Protocol):
    def read_versioned(self, key: str) -> tuple[bytes | None, object | None]: ...
    def put_if_revision(self, key: str, body: bytes,
                        expected_revision: object | None) -> None: ...


def _valid_etag(value: object) -> bool:
    if not isinstance(value, str) or len(value) < 3:
        return False
    if value.startswith("W/") or value[0] != '"' or value[-1] != '"':
        return False
    return all(0x21 <= ord(ch) <= 0xff and ord(ch) != 0x7f and ch != '"'
               for ch in value[1:-1])


class R2LicoesCASStore:
    """VersionedCASStore adapter over zeus_r2_espelho's signed HTTP layer."""
    def __init__(self, getenv=None, log_fn=None):
        self.getenv = getenv
        self.log_fn = log_fn

    @staticmethod
    def _check_key(key):
        if key != KEY_LICOES:
            raise CASContractError("CAS permitido somente para a chave canonica de licoes")

    def read_versioned(self, key):
        self._check_key(key)
        from zeus_r2_espelho import config, get, _bloqueado_por_teto
        cfg = config(getenv=self.getenv)
        if cfg is None:
            raise CASContractError("R2 sem credenciais/configuracao")
        if _bloqueado_por_teto(self.log_fn):
            raise CASContractError("guarda de operacoes R2 bloqueou a leitura")
        try:
            status, body, etag = get(key, cfg=cfg)
        except Exception as exc:
            raise CASContractError("falha de leitura R2") from exc
        if status == 404:
            return None, None
        if status != 200 or body is None:
            raise CASContractError("GET R2 falhou; estado nao e ausencia")
        if not _valid_etag(etag):
            raise CASContractError("R2 nao retornou ETag forte validavel")
        return bytes(body), etag

    def put_if_revision(self, key, body, expected_revision):
        self._check_key(key)
        from zeus_r2_espelho import config, _req, _bloqueado_por_teto, _uso_registrar
        cfg = config(getenv=self.getenv)
        if cfg is None:
            raise CASContractError("R2 sem credenciais/configuracao")
        if expected_revision is not None and not _valid_etag(expected_revision):
            raise CASContractError("revisao ETag invalida")
        if _bloqueado_por_teto(self.log_fn):
            raise CASContractError("guarda de operacoes R2 bloqueou a escrita")
        conditional = ({"If-None-Match": "*"} if expected_revision is None
                       else {"If-Match": expected_revision})
        payload = bytes(body)
        try:
            status, _headers, _response = _req(
                "PUT", key, cfg, corpo=payload,
                ctype="application/json; charset=utf-8",
                headers_extra=conditional)
        except Exception as exc:
            status = None
            error = exc
        else:
            error = None
        try:
            _uso_registrar("a", key, len(payload) if status in (200, 201) else "manter")
        except Exception:
            pass
        if status == 412:
            raise CASConflict("R2 conditional PUT conflict")
        if status not in (200, 201):
            raise CASContractError("R2 conditional PUT failed%s" %
                                    (" (transport)" if status is None else "")) from error


def update_json_list_cas(store: VersionedCASStore, key: str,
                         transform: Callable[[list[dict[str, Any]]], list[dict[str, Any]]],
                         *, max_attempts: int = 5) -> list[dict[str, Any]]:
    """Read/validate/transform/conditional PUT; retry 412 only, bounded."""
    if isinstance(max_attempts, bool) or not isinstance(max_attempts, int) or not 1 <= max_attempts <= 8:
        raise ValueError("max_attempts must be an integer from 1 to 8")
    for _ in range(max_attempts):
        body, revision = store.read_versioned(key)
        if body is None:
            if revision is not None:
                raise CASContractError("absent R2 object had a revision")
            current = []
        else:
            if revision is None:
                raise CASContractError("existing R2 object had no revision")
            try:
                decoded = json.loads(body.decode("utf-8"))
            except Exception as exc:
                raise CASContractError("existing lessons are not valid UTF-8 JSON") from exc
            if not isinstance(decoded, list) or any(not isinstance(row, dict) for row in decoded):
                raise CASContractError("existing lessons are not a list of objects")
            current = decoded
        updated = transform([dict(row) for row in current])
        if not isinstance(updated, list) or any(not isinstance(row, dict) for row in updated):
            raise CASContractError("transform returned an invalid lessons list")
        payload = json.dumps(updated, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        try:
            store.put_if_revision(key, payload, revision)
            return updated
        except CASConflict:
            continue
    raise CASConflict("R2 CAS contention exceeded %d attempts" % max_attempts)

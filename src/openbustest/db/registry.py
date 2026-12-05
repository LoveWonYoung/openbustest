"""Thread-safe registry managing loaded DBC/LDF databases and session bindings."""

from __future__ import annotations

import os
import re
import threading
from typing import Any

from .common import parse_hex_payload, resolve_file_path
from .dbc import DbcDatabase
from .ldf import LdfDatabase

Database = DbcDatabase | LdfDatabase

_DBC_EXTS = {".dbc", ".arxml", ".kcd", ".sym"}
_LDF_EXTS = {".ldf"}


def _detect_format(path: str, explicit: str = "auto") -> str:
    fmt = explicit.strip().lower()
    if fmt in ("dbc", "ldf"):
        return fmt
    if fmt != "auto":
        raise ValueError(f"format must be 'auto', 'dbc', or 'ldf', got {explicit!r}")
    ext = os.path.splitext(path)[1].lower()
    if ext in _LDF_EXTS:
        return "ldf"
    if ext in _DBC_EXTS:
        return "dbc"
    raise ValueError(
        f"cannot infer database format from extension {ext!r}; pass format='dbc' or format='ldf'"
    )


def _slugify(name: str) -> str:
    stem = os.path.splitext(os.path.basename(name))[0]
    cleaned = re.sub(r"[^A-Za-z0-9_.-]+", "_", stem).strip("_")
    return cleaned or "db"


def load_database(
    path: str,
    *,
    format: str = "auto",
    encoding: str | None = None,
    strict: bool = False,
) -> Database:
    resolved = resolve_file_path(path)
    kind = _detect_format(resolved, format)
    if kind == "ldf":
        return LdfDatabase(resolved, encoding=encoding)
    return DbcDatabase(resolved, encoding=encoding, strict=strict)


class DatabaseRegistry:
    """Own loaded DBC/LDF instances and optional session_id -> db_id bindings."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._dbs: dict[str, Database] = {}
        self._session_bindings: dict[str, str] = {}

    def _allocate_id(self, kind: str, path: str, alias: str | None) -> str:
        if alias is not None:
            key = alias.strip()
            if not key:
                raise ValueError("alias cannot be empty")
            return key
        base = f"{kind}-{_slugify(path)}"
        if base not in self._dbs:
            return base
        idx = 2
        while f"{base}-{idx}" in self._dbs:
            idx += 1
        return f"{base}-{idx}"

    def load(
        self,
        path: str,
        *,
        alias: str | None = None,
        format: str = "auto",
        encoding: str | None = None,
        strict: bool = False,
    ) -> dict[str, Any]:
        db = load_database(path, format=format, encoding=encoding, strict=strict)
        with self._lock:
            db_id = self._allocate_id(db.kind, db.path, alias)
            self._dbs[db_id] = db
            bound_sessions = [
                sid for sid, bound in self._session_bindings.items() if bound == db_id
            ]
        return {
            "db_id": db_id,
            "bound_sessions": bound_sessions,
            **db.summary(),
        }

    def get(self, db_id: str) -> Database:
        with self._lock:
            db = self._dbs.get(db_id)
        if db is None:
            raise ValueError(f"unknown db_id: {db_id}")
        return db

    def get_for_session(self, session_id: str, db_id: str | None = None) -> Database | None:
        with self._lock:
            target = db_id if db_id is not None else self._session_bindings.get(session_id)
            if target is None:
                return None
            db = self._dbs.get(target)
        if db is None:
            raise ValueError(f"unknown db_id: {target}")
        return db

    def bound_db_id(self, session_id: str) -> str | None:
        with self._lock:
            return self._session_bindings.get(session_id)

    def bind_session(self, session_id: str, db_id: str) -> dict[str, Any]:
        with self._lock:
            db = self._dbs.get(db_id)
            if db is None:
                raise ValueError(f"unknown db_id: {db_id}")
            self._session_bindings[session_id] = db_id
        return {
            "bound": True,
            "session_id": session_id,
            "db_id": db_id,
            "kind": db.kind,
        }

    def unbind_session(self, session_id: str) -> dict[str, Any]:
        with self._lock:
            previous = self._session_bindings.pop(session_id, None)
        return {
            "unbound": previous is not None,
            "session_id": session_id,
            "previous_db_id": previous,
        }

    def unload(self, db_id: str) -> dict[str, Any]:
        with self._lock:
            if db_id in ("all", "*"):
                removed_ids = list(self._dbs.keys())
                self._dbs.clear()
                self._session_bindings.clear()
                return {
                    "unloaded": True,
                    "db_ids": removed_ids,
                    "count": len(removed_ids),
                }
            if db_id not in self._dbs:
                raise ValueError(f"unknown db_id: {db_id}")
            del self._dbs[db_id]
            unbound = [
                sid for sid, bound in list(self._session_bindings.items()) if bound == db_id
            ]
            for sid in unbound:
                del self._session_bindings[sid]
        return {
            "unloaded": True,
            "db_id": db_id,
            "unbound_sessions": unbound,
        }

    def list_databases(self) -> dict[str, Any]:
        with self._lock:
            items = []
            for db_id, db in self._dbs.items():
                bound = [sid for sid, target in self._session_bindings.items() if target == db_id]
                items.append(
                    {
                        "db_id": db_id,
                        "bound_sessions": bound,
                        **db.summary(),
                    }
                )
        return {"databases": items, "count": len(items)}

    def inspect(
        self,
        db_id: str,
        *,
        message: int | str | None = None,
        signal: str | None = None,
        node: str | None = None,
        schedule: str | None = None,
        query: str | None = None,
        limit: int = 50,
    ) -> dict[str, Any]:
        if not 1 <= limit <= 500:
            raise ValueError(f"limit must be between 1 and 500, got {limit}")
        db = self.get(db_id)
        result = db.inspect(
            message=message,
            signal=signal,
            node=node,
            schedule=schedule,
            query=query,
            limit=limit,
        )
        return {"db_id": db_id, **result}

    def encode(
        self,
        db_id: str,
        message: int | str,
        signals: dict[str, Any],
        *,
        raw: bool = False,
    ) -> dict[str, Any]:
        db = self.get(db_id)
        return {"db_id": db_id, **db.encode(message, signals, raw=raw)}

    def decode(
        self,
        db_id: str,
        message: int | str,
        data: str | bytes,
        *,
        raw: bool = False,
    ) -> dict[str, Any]:
        db = self.get(db_id)
        max_len = 8 if db.kind == "ldf" else 64
        payload = parse_hex_payload(data, max_length=max_len)
        return {"db_id": db_id, **db.decode(message, payload, raw=raw)}

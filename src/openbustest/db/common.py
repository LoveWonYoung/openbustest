"""Shared helpers for DBC and LDF database parsing and serialization."""

from __future__ import annotations

import os
from typing import Any, Callable, TypeVar

T = TypeVar("T")

DEFAULT_ENCODINGS: tuple[str, ...] = ("utf-8-sig", "gb18030", "latin-1")


def resolve_file_path(path: str) -> str:
    if not isinstance(path, str) or not path.strip():
        raise ValueError("path must be a non-empty file path")
    resolved = os.path.abspath(os.path.expanduser(path.strip()))
    if not os.path.isfile(resolved):
        raise FileNotFoundError(f"database file not found: {resolved}")
    return resolved


def detect_file_encoding(path: str, encoding: str | None = None) -> str:
    """Detect a strict-decodable encoding via UTF-8 -> GB18030 -> Latin-1 fallback."""
    if encoding:
        return encoding
    with open(path, "rb") as fh:
        raw = fh.read()
    last_exc: Exception | None = None
    for candidate in DEFAULT_ENCODINGS:
        try:
            raw.decode(candidate, errors="strict")
            return candidate
        except UnicodeDecodeError as exc:
            last_exc = exc
            continue
    if last_exc is not None:
        raise last_exc
    return "latin-1"


def load_with_encoding_fallback(
    path: str,
    loader: Callable[[str], T],
    encoding: str | None = None,
) -> tuple[T, str]:
    """Detect file encoding strictly first, then invoke *loader(encoding)*."""
    chosen = detect_file_encoding(path, encoding=encoding)
    return loader(chosen), chosen


def parse_id_or_name(value: int | str) -> tuple[int | None, str | None]:
    """Return (int_id, None) if *value* looks like an integer/hex ID, else (None, name)."""
    if isinstance(value, bool):
        raise ValueError("frame/message identifier cannot be bool")
    if isinstance(value, int):
        return value, None
    if not isinstance(value, str) or not value.strip():
        raise ValueError("frame/message identifier must be a non-empty int or string")
    text = value.strip()
    lower = text.lower()
    if lower.startswith(("0x", "0b", "0o")) or text.isdigit():
        try:
            return int(text.replace("_", ""), 0), None
        except ValueError:
            pass
    return None, text


def parse_hex_payload(value: str | bytes | bytearray, *, max_length: int = 64) -> bytes:
    """Parse hex string or bytes into raw payload bytes."""
    if isinstance(value, (bytes, bytearray)):
        data = bytes(value)
    elif isinstance(value, str):
        compact = value.strip().replace("0x", "").replace("0X", "")
        for sep in (" ", "\t", "\r", "\n", ",", ":", "-", "_"):
            compact = compact.replace(sep, "")
        if len(compact) % 2:
            raise ValueError("data must contain two hex digits per byte")
        try:
            data = bytes.fromhex(compact)
        except ValueError as exc:
            raise ValueError("data contains non-hexadecimal characters") from exc
    else:
        raise ValueError("data must be a hexadecimal string or bytes")
    if len(data) > max_length:
        raise ValueError(f"data is {len(data)} bytes; maximum is {max_length}")
    return data


def to_json_value(value: Any) -> Any:
    """Convert cantools/ldfparser signal values to plain JSON-serializable types."""
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    if isinstance(value, (bytes, bytearray)):
        return bytes(value).hex(" ").upper()
    if isinstance(value, dict):
        return {str(k): to_json_value(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [to_json_value(v) for v in value]
    # cantools NamedSignalValue exposes .name and .value
    if hasattr(value, "name") and hasattr(value, "value"):
        return str(value.name)
    return str(value)

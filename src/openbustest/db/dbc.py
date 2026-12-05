"""DBC (and cantools-supported CAN database) parser, inspector and codec."""

from __future__ import annotations

import os
from typing import Any

import cantools

from .common import (
    load_with_encoding_fallback,
    parse_id_or_name,
    resolve_file_path,
    to_json_value,
)


def _signal_dict(sig: Any) -> dict[str, Any]:
    choices: dict[str, str] | None = None
    if sig.choices:
        choices = {str(k): str(v) for k, v in sig.choices.items()}
    return {
        "name": sig.name,
        "start_bit": int(sig.start),
        "length": int(sig.length),
        "byte_order": str(sig.byte_order),
        "is_signed": bool(sig.is_signed),
        "is_float": bool(getattr(sig, "is_float", False)),
        "scale": to_json_value(sig.scale),
        "offset": to_json_value(sig.offset),
        "minimum": to_json_value(sig.minimum),
        "maximum": to_json_value(sig.maximum),
        "unit": sig.unit,
        "initial": to_json_value(getattr(sig, "initial", None)),
        "is_multiplexer": bool(getattr(sig, "is_multiplexer", False)),
        "multiplexer_ids": (
            [int(x) for x in sig.multiplexer_ids] if getattr(sig, "multiplexer_ids", None) else None
        ),
        "choices": choices,
        "receivers": list(getattr(sig, "receivers", []) or []),
        "comment": getattr(sig, "comment", None),
    }


def _message_summary(msg: Any) -> dict[str, Any]:
    return {
        "name": msg.name,
        "can_id": int(msg.frame_id),
        "can_id_hex": f"0x{int(msg.frame_id):X}",
        "is_extended": bool(msg.is_extended_frame),
        "is_fd": bool(getattr(msg, "is_fd", False)),
        "length": int(msg.length),
        "senders": list(msg.senders or []),
        "cycle_time_ms": getattr(msg, "cycle_time", None),
        "signal_count": len(msg.signals),
        "comment": getattr(msg, "comment", None),
    }


def _message_detail(msg: Any) -> dict[str, Any]:
    data = _message_summary(msg)
    data["signals"] = [_signal_dict(sig) for sig in msg.signals]
    return data


class DbcDatabase:
    """In-memory CAN database backed by cantools."""

    kind: str = "dbc"

    def __init__(self, path: str, *, encoding: str | None = None, strict: bool = False) -> None:
        self.path = resolve_file_path(path)
        self.strict = strict
        self.db, self.encoding = load_with_encoding_fallback(
            self.path,
            lambda enc: cantools.database.load_file(self.path, encoding=enc, strict=strict),
            encoding=encoding,
        )
        self._by_id: dict[int, Any] = {int(m.frame_id): m for m in self.db.messages}
        self._by_name: dict[str, Any] = {m.name: m for m in self.db.messages}
        self._by_name_lower: dict[str, Any] = {m.name.lower(): m for m in self.db.messages}

    def summary(self) -> dict[str, Any]:
        nodes = [n.name for n in getattr(self.db, "nodes", []) or []]
        total_signals = sum(len(m.signals) for m in self.db.messages)
        return {
            "kind": self.kind,
            "path": self.path,
            "filename": os.path.basename(self.path),
            "encoding": self.encoding,
            "version": getattr(self.db, "version", None),
            "nodes": nodes,
            "node_count": len(nodes),
            "message_count": len(self.db.messages),
            "signal_count": total_signals,
        }

    def resolve_message(self, identifier: int | str) -> Any:
        msg_id, name = parse_id_or_name(identifier)
        if msg_id is not None:
            msg = self._by_id.get(msg_id)
            if msg is None:
                raise KeyError(f"CAN message ID 0x{msg_id:X} ({msg_id}) not found in DBC")
            return msg
        assert name is not None
        msg = self._by_name.get(name) or self._by_name_lower.get(name.lower())
        if msg is None:
            raise KeyError(f"CAN message {name!r} not found in DBC")
        return msg

    def inspect(
        self,
        *,
        message: int | str | None = None,
        signal: str | None = None,
        node: str | None = None,
        schedule: str | None = None,
        query: str | None = None,
        limit: int = 50,
    ) -> dict[str, Any]:
        if schedule is not None:
            raise ValueError("schedule inspection is only supported for LDF databases")

        if message is not None:
            msg = self.resolve_message(message)
            return {
                "kind": self.kind,
                "message": _message_detail(msg),
            }

        if signal is not None:
            needle = signal.strip().lower()
            matches: list[dict[str, Any]] = []
            for msg in self.db.messages:
                for sig in msg.signals:
                    if needle == sig.name.lower() or needle in sig.name.lower():
                        entry = _signal_dict(sig)
                        entry["message"] = msg.name
                        entry["can_id"] = int(msg.frame_id)
                        entry["can_id_hex"] = f"0x{int(msg.frame_id):X}"
                        matches.append(entry)
                        if len(matches) >= limit:
                            break
                if len(matches) >= limit:
                    break
            return {
                "kind": self.kind,
                "signal_query": signal,
                "matches": matches,
                "count": len(matches),
            }

        messages = list(self.db.messages)
        if node is not None:
            node_lower = node.strip().lower()
            tx_msgs = [
                _message_summary(m)
                for m in messages
                if any(s.lower() == node_lower for s in (m.senders or []))
            ]
            rx_msgs = [
                _message_summary(m)
                for m in messages
                if any(
                    any(r.lower() == node_lower for r in (sig.receivers or []))
                    for sig in m.signals
                )
            ]
            return {
                "kind": self.kind,
                "node": node,
                "tx_messages": tx_msgs[:limit],
                "rx_messages": rx_msgs[:limit],
                "tx_count": len(tx_msgs),
                "rx_count": len(rx_msgs),
            }

        if query is not None:
            q = query.strip().lower()
            matched_msgs: list[dict[str, Any]] = []
            for m in messages:
                in_msg = q in m.name.lower() or q in f"0x{int(m.frame_id):x}" or q in (
                    (m.comment or "").lower()
                )
                matched_sigs = [
                    s.name
                    for s in m.signals
                    if q in s.name.lower() or q in ((s.comment or "").lower())
                ]
                if in_msg or matched_sigs:
                    item = _message_summary(m)
                    if matched_sigs:
                        item["matched_signals"] = matched_sigs
                    matched_msgs.append(item)
                    if len(matched_msgs) >= limit:
                        break
            return {
                "kind": self.kind,
                "query": query,
                "messages": matched_msgs,
                "count": len(matched_msgs),
            }

        summaries = [_message_summary(m) for m in messages[:limit]]
        return {
            **self.summary(),
            "messages": summaries,
            "returned_count": len(summaries),
            "truncated": len(messages) > limit,
        }

    def encode(
        self,
        message: int | str,
        signals: dict[str, Any],
        *,
        raw: bool = False,
        padding: bool = False,
        strict: bool = False,
    ) -> dict[str, Any]:
        if not isinstance(signals, dict):
            raise ValueError("signals must be a dict mapping signal names to values")
        msg = self.resolve_message(message)

        # Fill unspecified non-multiplexed signals with initial/0 so callers can
        # pass only the subset of signals they want to modify.
        values: dict[str, Any] = {}
        provided_keys = set(signals.keys())
        for sig in msg.signals:
            if sig.name in provided_keys:
                values[sig.name] = signals[sig.name]
            elif getattr(sig, "multiplexer_ids", None) is None:
                init_val = getattr(sig, "initial", None)
                if init_val is not None:
                    values[sig.name] = init_val
                else:
                    values[sig.name] = 0
        # Preserve any extra keys (e.g., multiplexed signals) for cantools to validate.
        for key, val in signals.items():
            values[key] = val

        payload = bytes(
            msg.encode(
                values,
                scaling=not raw,
                padding=padding,
                strict=strict,
            )
        )
        return {
            "kind": self.kind,
            "message": msg.name,
            "can_id": int(msg.frame_id),
            "can_id_hex": f"0x{int(msg.frame_id):X}",
            "is_extended": bool(msg.is_extended_frame),
            "is_fd": bool(getattr(msg, "is_fd", False)),
            "data": payload.hex(" ").upper(),
            "data_bytes": list(payload),
            "data_length": len(payload),
            "signals": {k: to_json_value(v) for k, v in values.items()},
        }

    def decode(
        self,
        message: int | str,
        data: bytes,
        *,
        raw: bool = False,
        decode_choices: bool = True,
    ) -> dict[str, Any]:
        msg = self.resolve_message(message)
        decoded = msg.decode(
            data,
            decode_choices=decode_choices and not raw,
            scaling=not raw,
            allow_truncated=True,
        )
        return {
            "kind": self.kind,
            "message": msg.name,
            "can_id": int(msg.frame_id),
            "can_id_hex": f"0x{int(msg.frame_id):X}",
            "data": data.hex(" ").upper(),
            "data_length": len(data),
            "signals": {str(k): to_json_value(v) for k, v in decoded.items()},
        }

    def try_decode(
        self,
        can_id: int,
        data: bytes,
        *,
        decode_choices: bool = True,
    ) -> dict[str, Any] | None:
        msg = self._by_id.get(can_id)
        if msg is None:
            return None
        try:
            decoded = msg.decode(
                data,
                decode_choices=decode_choices,
                scaling=True,
                allow_truncated=True,
            )
        except Exception as exc:
            return {
                "message": msg.name,
                "decode_error": f"{type(exc).__name__}: {exc}",
            }
        return {
            "message": msg.name,
            "signals": {str(k): to_json_value(v) for k, v in decoded.items()},
        }

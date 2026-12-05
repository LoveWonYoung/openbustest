"""LDF (LIN 1.3 / 2.0 / 2.1 / 2.2A) parser, inspector and codec via ldfparser."""

from __future__ import annotations

import os
from typing import Any

import ldfparser

from .common import (
    load_with_encoding_fallback,
    parse_id_or_name,
    resolve_file_path,
    to_json_value,
)


def _encoding_type_dict(enc: Any) -> dict[str, Any] | None:
    if enc is None:
        return None
    physicals = []
    logicals = []
    for conv in getattr(enc, "converters", []) or []:
        if isinstance(conv, ldfparser.PhysicalValue):
            physicals.append(
                {
                    "phy_min": to_json_value(getattr(conv, "phy_min", None)),
                    "phy_max": to_json_value(getattr(conv, "phy_max", None)),
                    "scale": to_json_value(getattr(conv, "scale", None)),
                    "offset": to_json_value(getattr(conv, "offset", None)),
                    "unit": getattr(conv, "unit", None),
                }
            )
        elif isinstance(conv, ldfparser.LogicalValue):
            logicals.append(
                {
                    "phy_value": to_json_value(getattr(conv, "phy_value", None)),
                    "info": getattr(conv, "info", None),
                }
            )
    return {
        "name": getattr(enc, "name", None),
        "physical_values": physicals or None,
        "logical_values": logicals or None,
    }


def _signal_dict(sig: Any, *, offset: int | None = None, encoding_type: Any = None) -> dict[str, Any]:
    publisher = getattr(sig, "publisher", None)
    subscribers = getattr(sig, "subscribers", None) or []
    result: dict[str, Any] = {
        "name": sig.name,
        "width": int(sig.width),
        "init_value": to_json_value(getattr(sig, "init_value", None)),
        "is_array": bool(sig.is_array()) if callable(getattr(sig, "is_array", None)) else False,
        "publisher": getattr(publisher, "name", str(publisher)) if publisher is not None else None,
        "subscribers": [getattr(s, "name", str(s)) for s in subscribers],
    }
    if offset is not None:
        result["bit_offset"] = int(offset)
    if encoding_type is not None:
        result["encoding"] = _encoding_type_dict(encoding_type)
    return result


def _frame_summary(frame: Any) -> dict[str, Any]:
    publisher = getattr(frame, "publisher", None)
    signal_map = getattr(frame, "signal_map", []) or []
    return {
        "name": frame.name,
        "frame_id": int(frame.frame_id),
        "frame_id_hex": f"0x{int(frame.frame_id):02X}",
        "length": int(frame.length),
        "publisher": getattr(publisher, "name", str(publisher)) if publisher is not None else None,
        "signal_count": len(signal_map),
    }


def _frame_detail(frame: Any, converters: dict[str, Any]) -> dict[str, Any]:
    info = _frame_summary(frame)
    signals = []
    for offset, sig in getattr(frame, "signal_map", []) or []:
        signals.append(_signal_dict(sig, offset=offset, encoding_type=converters.get(sig.name)))
    info["signals"] = signals
    return info


def _schedule_dict(table: Any) -> dict[str, Any]:
    entries = []
    for entry in getattr(table, "schedule", []) or []:
        item: dict[str, Any] = {
            "delay_ms": to_json_value(getattr(entry, "delay", None)),
            "type": type(entry).__name__,
        }
        frame = getattr(entry, "frame", None)
        if frame is not None:
            item["frame"] = getattr(frame, "name", str(frame))
            if hasattr(frame, "frame_id"):
                item["frame_id"] = int(frame.frame_id)
                item["frame_id_hex"] = f"0x{int(frame.frame_id):02X}"
        entries.append(item)
    return {
        "name": table.name,
        "entry_count": len(entries),
        "entries": entries,
    }


def _slave_dict(slave: Any) -> dict[str, Any]:
    product_id = getattr(slave, "product_id", None)
    return {
        "name": slave.name,
        "protocol_version": str(getattr(slave, "lin_protocol", "")),
        "configured_nad": getattr(slave, "configured_nad", None),
        "configured_nad_hex": (
            f"0x{int(slave.configured_nad):02X}"
            if getattr(slave, "configured_nad", None) is not None
            else None
        ),
        "initial_nad": getattr(slave, "initial_nad", None),
        "initial_nad_hex": (
            f"0x{int(slave.initial_nad):02X}"
            if getattr(slave, "initial_nad", None) is not None
            else None
        ),
        "product_id": (
            {
                "supplier_id": getattr(product_id, "supplier_id", None),
                "function_id": getattr(product_id, "function_id", None),
                "variant": getattr(product_id, "variant", None),
            }
            if product_id is not None
            else None
        ),
        "p2_min_ms": to_json_value(getattr(slave, "p2_min", None)),
        "st_min_ms": to_json_value(getattr(slave, "st_min", None)),
    }


class LdfDatabase:
    """In-memory LIN Description File (LDF) database backed by ldfparser."""

    kind: str = "ldf"

    def __init__(self, path: str, *, encoding: str | None = None) -> None:
        self.path = resolve_file_path(path)
        self.ldf, self.encoding = load_with_encoding_fallback(
            self.path,
            lambda enc: ldfparser.parse_ldf(self.path, encoding=enc),
            encoding=encoding,
        )
        self._frames = list(self.ldf.get_unconditional_frames())
        self._by_id: dict[int, Any] = {int(f.frame_id): f for f in self._frames}
        self._by_name: dict[str, Any] = {f.name: f for f in self._frames}
        self._by_name_lower: dict[str, Any] = {f.name.lower(): f for f in self._frames}

    def summary(self) -> dict[str, Any]:
        master = self.ldf.get_master()
        slaves = list(self.ldf.get_slaves())
        schedules = list(self.ldf.get_schedule_tables())
        return {
            "kind": self.kind,
            "path": self.path,
            "filename": os.path.basename(self.path),
            "encoding": self.encoding,
            "protocol_version": str(self.ldf.get_protocol_version()),
            "language_version": str(self.ldf.get_language_version()),
            "baudrate": int(self.ldf.get_baudrate()),
            "channel": self.ldf.get_channel(),
            "master": {
                "name": master.name,
                "timebase_ms": to_json_value(getattr(master, "timebase", None)),
                "jitter_ms": to_json_value(getattr(master, "jitter", None)),
            }
            if master is not None
            else None,
            "slaves": [_slave_dict(s) for s in slaves],
            "frame_count": len(self._frames),
            "signal_count": len(list(self.ldf.get_signals())),
            "schedule_tables": [t.name for t in schedules],
        }

    def resolve_frame(self, identifier: int | str) -> Any:
        frame_id, name = parse_id_or_name(identifier)
        if frame_id is not None:
            frame = self._by_id.get(frame_id)
            if frame is None:
                raise KeyError(f"LIN frame ID 0x{frame_id:02X} ({frame_id}) not found in LDF")
            return frame
        assert name is not None
        frame = self._by_name.get(name) or self._by_name_lower.get(name.lower())
        if frame is None:
            raise KeyError(f"LIN frame {name!r} not found in LDF")
        return frame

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
        converters = self.ldf.converters

        if schedule is not None:
            tables = list(self.ldf.get_schedule_tables())
            if schedule.strip() in ("*", "all", ""):
                return {
                    "kind": self.kind,
                    "schedule_tables": [_schedule_dict(t) for t in tables[:limit]],
                    "count": len(tables),
                }
            target = schedule.strip().lower()
            matched = [t for t in tables if t.name.lower() == target]
            if not matched:
                raise KeyError(f"LIN schedule table {schedule!r} not found in LDF")
            return {
                "kind": self.kind,
                "schedule_table": _schedule_dict(matched[0]),
            }

        if message is not None:
            frame = self.resolve_frame(message)
            return {
                "kind": self.kind,
                "frame": _frame_detail(frame, converters),
            }

        if signal is not None:
            needle = signal.strip().lower()
            matches: list[dict[str, Any]] = []
            for frame in self._frames:
                for offset, sig in getattr(frame, "signal_map", []) or []:
                    if needle == sig.name.lower() or needle in sig.name.lower():
                        entry = _signal_dict(
                            sig, offset=offset, encoding_type=converters.get(sig.name)
                        )
                        entry["frame"] = frame.name
                        entry["frame_id"] = int(frame.frame_id)
                        entry["frame_id_hex"] = f"0x{int(frame.frame_id):02X}"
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

        if node is not None:
            node_lower = node.strip().lower()
            master = self.ldf.get_master()
            slave_info = next(
                (_slave_dict(s) for s in self.ldf.get_slaves() if s.name.lower() == node_lower),
                None,
            )
            pub_frames = [
                _frame_summary(f)
                for f in self._frames
                if f.publisher is not None and f.publisher.name.lower() == node_lower
            ]
            sub_frames = [
                _frame_summary(f)
                for f in self._frames
                if any(
                    any(sub.name.lower() == node_lower for sub in (sig.subscribers or []))
                    for _, sig in (f.signal_map or [])
                )
            ]
            return {
                "kind": self.kind,
                "node": node,
                "is_master": master is not None and master.name.lower() == node_lower,
                "slave_info": slave_info,
                "published_frames": pub_frames[:limit],
                "subscribed_frames": sub_frames[:limit],
            }

        if query is not None:
            q = query.strip().lower()
            matched_frames: list[dict[str, Any]] = []
            for f in self._frames:
                in_frame = q in f.name.lower() or q in f"0x{int(f.frame_id):02x}"
                matched_sigs = [
                    sig.name for _, sig in (f.signal_map or []) if q in sig.name.lower()
                ]
                if in_frame or matched_sigs:
                    item = _frame_summary(f)
                    if matched_sigs:
                        item["matched_signals"] = matched_sigs
                    matched_frames.append(item)
                    if len(matched_frames) >= limit:
                        break
            return {
                "kind": self.kind,
                "query": query,
                "frames": matched_frames,
                "count": len(matched_frames),
            }

        summaries = [_frame_summary(f) for f in self._frames[:limit]]
        return {
            **self.summary(),
            "frames": summaries,
            "returned_count": len(summaries),
            "truncated": len(self._frames) > limit,
        }

    def encode(
        self,
        message: int | str,
        signals: dict[str, Any],
        *,
        raw: bool = False,
    ) -> dict[str, Any]:
        if not isinstance(signals, dict):
            raise ValueError("signals must be a dict mapping signal names to values")
        frame = self.resolve_frame(message)
        converters = self.ldf.converters

        if raw:
            values: dict[str, Any] = {}
            for _, sig in getattr(frame, "signal_map", []) or []:
                if sig.name in signals:
                    values[sig.name] = signals[sig.name]
                else:
                    values[sig.name] = sig.init_value
            payload = bytes(frame.encode_raw(values))
        else:
            # Start from raw init values decoded into physical/logical domain so
            # unspecified signals retain their LDF initial values cleanly.
            init_raw = {sig.name: sig.init_value for _, sig in (frame.signal_map or [])}
            base_bytes = frame.encode_raw(init_raw)
            values = dict(frame.decode(base_bytes, converters))
            for key, val in signals.items():
                values[key] = val
            payload = bytes(frame.encode(values, converters))

        publisher = getattr(frame, "publisher", None)
        return {
            "kind": self.kind,
            "frame": frame.name,
            "frame_id": int(frame.frame_id),
            "frame_id_hex": f"0x{int(frame.frame_id):02X}",
            "publisher": getattr(publisher, "name", str(publisher)) if publisher is not None else None,
            "data": payload.hex(" ").upper(),
            "data_bytes": list(payload),
            "data_length": len(payload),
            "signals": {str(k): to_json_value(v) for k, v in values.items()},
        }

    def decode(
        self,
        message: int | str,
        data: bytes,
        *,
        raw: bool = False,
        keep_unit: bool = False,
    ) -> dict[str, Any]:
        frame = self.resolve_frame(message)
        buf = bytearray(data)
        if len(buf) < int(frame.length):
            buf.extend(b"\x00" * (int(frame.length) - len(buf)))
        elif len(buf) > int(frame.length):
            buf = buf[: int(frame.length)]

        if raw:
            decoded = frame.decode_raw(buf)
        else:
            decoded = frame.decode(buf, self.ldf.converters, keep_unit=keep_unit)

        publisher = getattr(frame, "publisher", None)
        return {
            "kind": self.kind,
            "frame": frame.name,
            "frame_id": int(frame.frame_id),
            "frame_id_hex": f"0x{int(frame.frame_id):02X}",
            "publisher": getattr(publisher, "name", str(publisher)) if publisher is not None else None,
            "data": bytes(data).hex(" ").upper(),
            "data_length": len(data),
            "signals": {str(k): to_json_value(v) for k, v in decoded.items()},
        }

    def try_decode(self, frame_id: int, data: bytes) -> dict[str, Any] | None:
        frame = self._by_id.get(frame_id)
        if frame is None:
            return None
        try:
            buf = bytearray(data)
            if len(buf) < int(frame.length):
                buf.extend(b"\x00" * (int(frame.length) - len(buf)))
            elif len(buf) > int(frame.length):
                buf = buf[: int(frame.length)]
            decoded = frame.decode(buf, self.ldf.converters)
        except Exception as exc:
            return {
                "frame": frame.name,
                "decode_error": f"{type(exc).__name__}: {exc}",
            }
        return {
            "frame": frame.name,
            "signals": {str(k): to_json_value(v) for k, v in decoded.items()},
        }

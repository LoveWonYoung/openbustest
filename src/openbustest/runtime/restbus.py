"""Signal-level Restbus periodic simulator backed by preset_rs native CanPeriodic."""

from __future__ import annotations

from dataclasses import dataclass, field
import threading
from typing import Any, Callable

from openbustest.db.dbc import DbcDatabase

from .bench import CanChannelSpec, RestbusFrameSpec
from .transport import CanFrame, CanPort, PeriodicHandle


@dataclass
class _RestbusEntry:
    message_name: str
    can_id: int
    is_extended: bool
    is_fd: bool
    brs: bool
    period_ms: int
    padding: bool
    signals: dict[str, Any] = field(default_factory=dict)
    handle: PeriodicHandle | None = None
    last_payload: bytes = b""


class RestbusSimulator:
    """Manage periodic CAN/CAN-FD frames with dynamic signal updates."""

    def __init__(
        self,
        port: CanPort,
        spec: CanChannelSpec,
        db: DbcDatabase | None,
        *,
        on_event: Callable[[str, str, dict[str, Any]], None] | None = None,
    ) -> None:
        self._port = port
        self._spec = spec
        self._db = db
        self._on_event = on_event
        self._lock = threading.RLock()
        self._entries: dict[str, _RestbusEntry] = {}
        self._signal_to_messages: dict[str, list[str]] = {}
        if db is not None:
            for msg in db.db.messages:
                for sig in msg.signals:
                    self._signal_to_messages.setdefault(sig.name, []).append(msg.name)

    def _require_db(self) -> DbcDatabase:
        if self._db is None:
            raise RuntimeError(f"CAN channel {self._spec.name!r} has no DBC configured for Restbus")
        return self._db

    def _resolve_signal_message(self, signal_name: str, message: str | int | None = None) -> str:
        db = self._require_db()
        if message is not None:
            return db.resolve_message(message).name
        candidates = self._signal_to_messages.get(signal_name, [])
        if not candidates:
            raise KeyError(f"Signal {signal_name!r} not found in DBC for channel {self._spec.name!r}")
        if len(candidates) > 1:
            raise ValueError(
                f"Signal {signal_name!r} exists in multiple messages {candidates}; pass message= explicitly"
            )
        return candidates[0]

    def _encode_and_restart(self, entry: _RestbusEntry) -> bytes:
        db = self._require_db()
        encoded = db.encode(entry.message_name, entry.signals, padding=entry.padding)
        payload = bytes(encoded["data_bytes"])
        frame = CanFrame(
            can_id=entry.can_id,
            data=payload,
            direction="tx",
            is_fd=entry.is_fd,
            brs=entry.brs,
            is_extended=entry.is_extended,
        )
        old_handle = entry.handle
        new_handle = self._port.start_periodic([frame], entry.period_ms)
        entry.handle = new_handle
        entry.last_payload = payload
        if old_handle is not None:
            try:
                old_handle.close()
            except Exception:
                pass
        return payload

    def start_from_specs(self, specs: list[RestbusFrameSpec]) -> None:
        for item in specs:
            self.start_message(
                item.message,
                period_ms=item.period_ms,
                signals=item.signals,
                is_fd=item.is_fd,
                brs=item.brs,
                padding=item.padding,
            )

    def start_message(
        self,
        message: str | int,
        *,
        period_ms: int | None = None,
        signals: dict[str, Any] | None = None,
        is_fd: bool | None = None,
        brs: bool | None = None,
        padding: bool = False,
    ) -> dict[str, Any]:
        db = self._require_db()
        msg = db.resolve_message(message)
        eff_period = period_ms if period_ms is not None else getattr(msg, "cycle_time", None)
        if not eff_period or int(eff_period) < 1:
            raise ValueError(
                f"Message {msg.name!r} has no cycle_time in DBC; pass period_ms explicitly"
            )

        with self._lock:
            existing = self._entries.get(msg.name)
            merged_signals = dict(existing.signals) if existing else {}
            if signals:
                merged_signals.update(signals)

            eff_fd = self._spec.is_fd if is_fd is None else bool(is_fd)
            eff_brs = self._spec.brs if brs is None else bool(brs)
            if existing is None:
                entry = _RestbusEntry(
                    message_name=msg.name,
                    can_id=int(msg.frame_id),
                    is_extended=bool(msg.is_extended_frame),
                    is_fd=eff_fd,
                    brs=eff_brs,
                    period_ms=int(eff_period),
                    padding=padding,
                    signals=merged_signals,
                )
                self._entries[msg.name] = entry
            else:
                entry = existing
                entry.period_ms = int(eff_period)
                entry.is_fd = eff_fd
                entry.brs = eff_brs
                entry.padding = padding
                entry.signals = merged_signals

            payload = self._encode_and_restart(entry)

        if self._on_event:
            self._on_event(
                "restbus.start",
                f"{msg.name} (0x{entry.can_id:X}) every {entry.period_ms}ms",
                {"message": msg.name, "period_ms": entry.period_ms, "signals": dict(entry.signals)},
            )
        return {
            "message": msg.name,
            "can_id": entry.can_id,
            "period_ms": entry.period_ms,
            "data": payload.hex(" ").upper(),
            "signals": dict(entry.signals),
        }

    def set_signal(
        self,
        signal_name: str,
        value: Any,
        *,
        message: str | int | None = None,
        period_ms: int | None = None,
    ) -> dict[str, Any]:
        return self.set_signals({signal_name: value}, message=message, period_ms=period_ms)

    def set_signals(
        self,
        updates: dict[str, Any],
        *,
        message: str | int | None = None,
        period_ms: int | None = None,
    ) -> dict[str, Any]:
        if not updates:
            return {}
        grouped: dict[str, dict[str, Any]] = {}
        for sig_name, val in updates.items():
            msg_name = self._resolve_signal_message(sig_name, message=message)
            grouped.setdefault(msg_name, {})[sig_name] = val

        results: dict[str, Any] = {}
        with self._lock:
            for msg_name, sig_values in grouped.items():
                entry = self._entries.get(msg_name)
                if entry is None:
                    res = self.start_message(msg_name, period_ms=period_ms, signals=sig_values)
                    results[msg_name] = res
                else:
                    if period_ms is not None:
                        entry.period_ms = int(period_ms)
                    entry.signals.update(sig_values)
                    payload = self._encode_and_restart(entry)
                    results[msg_name] = {
                        "message": msg_name,
                        "can_id": entry.can_id,
                        "period_ms": entry.period_ms,
                        "data": payload.hex(" ").upper(),
                        "signals": dict(entry.signals),
                    }
                    if self._on_event:
                        summary = ", ".join(f"{k}={v}" for k, v in sig_values.items())
                        self._on_event(
                            "restbus.set_signal",
                            f"{msg_name}: {summary}",
                            {"message": msg_name, "updates": dict(sig_values)},
                        )
        return results

    def stop_message(self, message: str | int) -> None:
        db = self._require_db()
        msg_name = db.resolve_message(message).name
        with self._lock:
            entry = self._entries.pop(msg_name, None)
        if entry and entry.handle is not None:
            entry.handle.close()
        if self._on_event and entry is not None:
            self._on_event("restbus.stop", f"Stopped {msg_name}", {"message": msg_name})

    def active_messages(self) -> list[dict[str, Any]]:
        with self._lock:
            return [
                {
                    "message": e.message_name,
                    "can_id": e.can_id,
                    "period_ms": e.period_ms,
                    "data": e.last_payload.hex(" ").upper(),
                    "signals": dict(e.signals),
                }
                for e in self._entries.values()
            ]

    def stop_all(self) -> None:
        with self._lock:
            entries = list(self._entries.values())
            self._entries.clear()
        for entry in entries:
            if entry.handle is not None:
                try:
                    entry.handle.close()
                except Exception:
                    pass

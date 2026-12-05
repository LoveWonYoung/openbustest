"""High-level LIN bus interface with LDF signal encode/decode and frame buffer."""

from __future__ import annotations

from collections import deque
import threading
import time
from typing import Any, Callable

from openbustest.db.ldf import LdfDatabase

from .bench import LinChannelSpec, parse_hex_bytes, parse_int
from .transport import LinFrame, LinPort


class LinBus:
    """High-level test interface for a single LIN channel."""

    def __init__(
        self,
        spec: LinChannelSpec,
        port: LinPort,
        db: LdfDatabase | None = None,
        *,
        ring_size: int = 10_000,
        on_event: Callable[[str, str, dict[str, Any]], None] | None = None,
    ) -> None:
        self.spec = spec
        self.name = spec.name
        self.port = port
        self.db = db
        self._on_event = on_event
        self._lock = threading.RLock()
        self._frames: deque[LinFrame] = deque(maxlen=ring_size)
        self._start_time = time.monotonic()

    def _record(self, frame: LinFrame) -> LinFrame:
        now = frame.host_time if frame.host_time > 0 else time.monotonic()
        stamped = LinFrame(
            frame_id=frame.frame_id,
            data=frame.data,
            direction=frame.direction,
            classic_checksum=frame.classic_checksum,
            checksum_known=frame.checksum_known,
            timestamp_us=frame.timestamp_us,
            host_time=now,
        )
        with self._lock:
            self._frames.append(stamped)
        return stamped

    def write(self, frame_id: int | str, data: bytes | bytearray | str) -> LinFrame:
        fid = parse_int(frame_id)
        payload = parse_hex_bytes(data)
        self.port.master_write(fid, payload)
        frame = self._record(LinFrame(frame_id=fid, data=payload, direction="tx"))
        if self._on_event:
            self._on_event(
                "lin.write",
                f"{frame.frame_id_hex} [{frame.data_hex}]",
                {"channel": self.name, "frame_id": fid, "data": frame.data_hex},
            )
        return frame

    def write_frame(self, frame: str | int, signals: dict[str, Any]) -> dict[str, Any]:
        if self.db is None:
            raise RuntimeError(f"LIN channel {self.name!r} has no LDF configured")
        encoded = self.db.encode(frame, signals)
        payload = bytes(encoded["data_bytes"])
        self.write(encoded["frame_id"], payload)
        return encoded

    def read(self, frame_id: int | str, *, timeout_ms: int = 100) -> LinFrame:
        fid = parse_int(frame_id)
        raw = self.port.master_read(fid, timeout_ms=timeout_ms)
        frame = self._record(raw)
        if self._on_event:
            self._on_event(
                "lin.read",
                f"{frame.frame_id_hex} -> [{frame.data_hex}]",
                {"channel": self.name, "frame_id": fid, "data": frame.data_hex},
            )
        return frame

    def read_signals(self, frame: str | int, *, timeout_ms: int = 100) -> dict[str, Any]:
        if self.db is None:
            raise RuntimeError(f"LIN channel {self.name!r} has no LDF configured")
        resolved = self.db.resolve_frame(frame)
        raw = self.read(int(resolved.frame_id), timeout_ms=timeout_ms)
        return self.db.decode(int(resolved.frame_id), raw.data)

    def set_slave_response(
        self,
        frame_id: int | str,
        data: bytes | bytearray | str,
        *,
        classic_checksum: bool = False,
        single_shot: bool = False,
    ) -> None:
        fid = parse_int(frame_id)
        payload = parse_hex_bytes(data)
        self.port.slave_set_response(
            fid,
            payload,
            classic_checksum=classic_checksum,
            single_shot=single_shot,
        )
        if self._on_event:
            self._on_event(
                "lin.slave_set_response",
                f"0x{fid:02X} [{payload.hex(' ').upper()}]",
                {"channel": self.name, "frame_id": fid},
            )

    def clear_slave_response(self, frame_id: int | str) -> None:
        fid = parse_int(frame_id)
        self.port.slave_clear_response(fid)

    def wakeup(self) -> None:
        self.port.wakeup()
        if self._on_event:
            self._on_event("lin.wakeup", f"LIN wakeup on {self.name}", {"channel": self.name})

    def snapshot_frames(
        self,
        *,
        window_s: float = 3.0,
        around_time: float | None = None,
        max_frames: int = 200,
        decode: bool = True,
    ) -> list[dict[str, Any]]:
        anchor = around_time if around_time is not None else time.monotonic()
        t_min = anchor - window_s
        t_max = anchor + 0.5
        with self._lock:
            selected = [f for f in self._frames if t_min <= f.host_time <= t_max]
        if len(selected) > max_frames:
            selected = selected[-max_frames:]
        out: list[dict[str, Any]] = []
        for f in selected:
            entry: dict[str, Any] = {
                "channel": self.name,
                "rel_s": round(f.host_time - self._start_time, 6),
                "timestamp_us": f.timestamp_us,
                "dir": f.direction,
                "id": f.frame_id_hex,
                "data": f.data_hex,
            }
            if decode and self.db is not None:
                dec = self.db.try_decode(f.frame_id, f.data)
                if dec and "signals" in dec:
                    entry["frame"] = dec["frame"]
                    entry["signals"] = dec["signals"]
            out.append(entry)
        return out

    def close(self) -> None:
        pass

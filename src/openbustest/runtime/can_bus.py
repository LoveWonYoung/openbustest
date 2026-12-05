"""High-level CAN/CAN-FD bus interface with background observer, signal cache, and wait assertions."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
import threading
import time
from typing import Any, Callable

from openbustest.db.dbc import DbcDatabase

from .bench import CanChannelSpec, parse_hex_bytes, parse_int
from .restbus import RestbusSimulator
from .transport import BusLoadStats, CanFrame, CanPort, RxQueueStats


@dataclass(frozen=True)
class SignalSample:
    name: str
    value: Any
    message: str
    can_id: int
    timestamp_us: int
    host_time: float
    direction: str


def _values_match(actual: Any, expected: Any, tol: float | None = None) -> bool:
    if tol is not None and isinstance(actual, (int, float)) and isinstance(expected, (int, float)):
        return abs(float(actual) - float(expected)) <= tol
    if actual == expected:
        return True
    if isinstance(actual, str) and isinstance(expected, str):
        return actual.strip().lower() == expected.strip().lower()
    if isinstance(actual, (int, float)) and isinstance(expected, (int, float)):
        return float(actual) == float(expected)
    return str(actual) == str(expected)


class CanBus:
    """High-level test interface for a single CAN/CAN-FD channel."""

    def __init__(
        self,
        spec: CanChannelSpec,
        port: CanPort,
        db: DbcDatabase | None = None,
        *,
        ring_size: int = 20_000,
        poll_interval_s: float = 0.002,
        on_event: Callable[[str, str, dict[str, Any]], None] | None = None,
    ) -> None:
        self.spec = spec
        self.name = spec.name
        self.port = port
        self.db = db
        self._poll_interval_s = poll_interval_s
        self._on_event = on_event

        self._lock = threading.RLock()
        self._cond = threading.Condition(self._lock)
        self._frames: deque[CanFrame] = deque(maxlen=ring_size)
        self._signals: dict[str, SignalSample] = {}
        self._start_time = time.monotonic()
        self._stop_evt = threading.Event()

        self.restbus = RestbusSimulator(port, spec, db, on_event=on_event)

        self._thread = threading.Thread(
            target=self._observer_loop,
            name=f"obt-can-{spec.name}",
            daemon=True,
        )
        self._thread.start()

        if spec.restbus:
            self.restbus.start_from_specs(spec.restbus)

    def _observer_loop(self) -> None:
        while not self._stop_evt.is_set():
            try:
                batch = self.port.try_read_events(256)
            except Exception:
                if self._stop_evt.is_set():
                    break
                time.sleep(0.01)
                continue

            if not batch:
                self._stop_evt.wait(self._poll_interval_s)
                continue

            now = time.monotonic()
            with self._cond:
                for raw in batch:
                    frame = (
                        raw
                        if raw.host_time > 0.0
                        else CanFrame(
                            can_id=raw.can_id,
                            data=raw.data,
                            direction=raw.direction,
                            is_fd=raw.is_fd,
                            brs=raw.brs,
                            is_extended=raw.is_extended,
                            is_remote=raw.is_remote,
                            esi=raw.esi,
                            timestamp_us=raw.timestamp_us,
                            sequence=raw.sequence,
                            transaction_id=raw.transaction_id,
                            host_time=now,
                        )
                    )
                    self._frames.append(frame)
                    self._update_signals_locked(frame)
                self._cond.notify_all()

    def _update_signals_locked(self, frame: CanFrame) -> None:
        if self.db is None or frame.is_remote:
            return
        decoded = self.db.try_decode(frame.can_id, frame.data)
        if not decoded or "signals" not in decoded:
            return
        msg_name = decoded["message"]
        for sig_name, val in decoded["signals"].items():
            self._signals[sig_name] = SignalSample(
                name=sig_name,
                value=val,
                message=msg_name,
                can_id=frame.can_id,
                timestamp_us=frame.timestamp_us,
                host_time=frame.host_time,
                direction=frame.direction,
            )

    def send(
        self,
        can_id: int | str,
        data: bytes | bytearray | str,
        *,
        is_fd: bool | None = None,
        brs: bool | None = None,
        is_extended: bool | None = None,
        is_remote: bool = False,
    ) -> CanFrame:
        cid = parse_int(can_id)
        payload = parse_hex_bytes(data)
        eff_fd = self.spec.is_fd if is_fd is None else bool(is_fd)
        eff_brs = self.spec.brs if brs is None else bool(brs)
        eff_ext = (cid > 0x7FF) if is_extended is None else bool(is_extended)
        self.port.write(
            cid,
            payload,
            is_fd=eff_fd,
            brs=eff_brs,
            is_extended=eff_ext,
            is_remote=is_remote,
        )
        frame = CanFrame(
            can_id=cid,
            data=payload,
            direction="tx",
            is_fd=eff_fd,
            brs=eff_brs,
            is_extended=eff_ext,
            is_remote=is_remote,
            host_time=time.monotonic(),
        )
        if self._on_event:
            self._on_event(
                "can.send",
                f"{frame.can_id_hex} [{frame.data_hex}]",
                {"channel": self.name, "can_id": cid, "data": frame.data_hex},
            )
        return frame

    def send_message(
        self,
        message: str | int,
        signals: dict[str, Any],
        *,
        is_fd: bool | None = None,
        brs: bool | None = None,
        padding: bool = False,
    ) -> dict[str, Any]:
        if self.db is None:
            raise RuntimeError(f"CAN channel {self.name!r} has no DBC configured")
        encoded = self.db.encode(message, signals, padding=padding)
        payload = bytes(encoded["data_bytes"])
        self.send(
            encoded["can_id"],
            payload,
            is_fd=self.spec.is_fd if is_fd is None else is_fd,
            brs=self.spec.brs if brs is None else brs,
            is_extended=encoded["is_extended"],
        )
        return encoded

    def get_signal(self, name: str, default: Any = None) -> Any:
        with self._lock:
            sample = self._signals.get(name)
            return sample.value if sample is not None else default

    def signal_sample(self, name: str) -> SignalSample | None:
        with self._lock:
            return self._signals.get(name)

    def wait_signal(
        self,
        name: str,
        expected: Any = ...,
        *,
        predicate: Callable[[Any], bool] | None = None,
        timeout_ms: int = 1000,
        tol: float | None = None,
        fresh: bool = False,
    ) -> SignalSample:
        """Wait until a DBC signal matches expected value or predicate."""
        if expected is ... and predicate is None:
            raise ValueError("Provide either expected value or predicate")
        start = time.monotonic()
        deadline = start + (timeout_ms / 1000.0)

        def _matches(sample: SignalSample | None) -> bool:
            if sample is None:
                return False
            if fresh and sample.host_time < start:
                return False
            if predicate is not None:
                return bool(predicate(sample.value))
            return _values_match(sample.value, expected, tol=tol)

        with self._cond:
            while True:
                sample = self._signals.get(name)
                if _matches(sample):
                    assert sample is not None
                    if self._on_event:
                        elapsed_ms = (time.monotonic() - start) * 1000.0
                        self._on_event(
                            "can.wait_signal",
                            f"{name} == {sample.value!r} ({elapsed_ms:.1f} ms)",
                            {"channel": self.name, "signal": name, "value": sample.value, "elapsed_ms": round(elapsed_ms, 2)},
                        )
                    return sample
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    last_val = sample.value if sample is not None else "<never seen>"
                    target_desc = repr(expected) if predicate is None else "<predicate>"
                    raise TimeoutError(
                        f"Timed out after {timeout_ms}ms waiting for signal {name!r} "
                        f"to match {target_desc} on channel {self.name!r} (last value: {last_val!r})"
                    )
                self._cond.wait(timeout=min(remaining, 0.05))

    def wait_frame(
        self,
        can_id: int | str,
        *,
        direction: str | None = "rx",
        predicate: Callable[[CanFrame], bool] | None = None,
        timeout_ms: int = 1000,
    ) -> CanFrame:
        """Wait for a new CAN frame matching can_id (and optional predicate) arriving after call start."""
        target_id = parse_int(can_id)
        start = time.monotonic()
        deadline = start + (timeout_ms / 1000.0)
        seen_count = 0

        with self._cond:
            # Skip frames already buffered before wait_frame started.
            seen_count = len(self._frames)
            while True:
                frames_list = list(self._frames)
                # Inspect frames added since last check (or recent frames with host_time >= start)
                for f in frames_list[max(0, seen_count - 1):]:
                    if f.host_time < start:
                        continue
                    if f.can_id != target_id:
                        continue
                    if direction is not None and f.direction != direction:
                        continue
                    if predicate is not None and not predicate(f):
                        continue
                    if self._on_event:
                        elapsed_ms = (time.monotonic() - start) * 1000.0
                        self._on_event(
                            "can.wait_frame",
                            f"{f.can_id_hex} [{f.data_hex}] ({elapsed_ms:.1f} ms)",
                            {"channel": self.name, "can_id": target_id, "data": f.data_hex},
                        )
                    return f
                seen_count = len(frames_list)
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise TimeoutError(
                        f"Timed out after {timeout_ms}ms waiting for CAN frame 0x{target_id:X} on {self.name!r}"
                    )
                self._cond.wait(timeout=min(remaining, 0.05))

    def snapshot_frames(
        self,
        *,
        window_s: float = 3.0,
        around_time: float | None = None,
        max_frames: int = 200,
        decode: bool = True,
    ) -> list[dict[str, Any]]:
        """Capture a decoded slice of recent bus traffic for failure evidence."""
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
                "id": f.can_id_hex,
                "fd": f.is_fd,
                "data": f.data_hex,
            }
            if decode and self.db is not None and not f.is_remote:
                dec = self.db.try_decode(f.can_id, f.data)
                if dec and "signals" in dec:
                    entry["message"] = dec["message"]
                    entry["signals"] = dec["signals"]
            out.append(entry)
        return out

    def export_asc(self, path: str | Path) -> Path:
        """Export buffered frames in standard Vector ASC format."""
        out_path = Path(path)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        with self._lock:
            frames = list(self._frames)
        header_date = datetime.now().strftime("%a %b %d %I:%M:%S %p %Y")
        lines = [
            f"date {header_date}",
            "base hex  timestamps absolute",
            "internal events logged",
            f"Begin Triggerblock {header_date}",
        ]
        ch_num = self.spec.channel + 1
        for f in frames:
            rel = max(0.0, f.host_time - self._start_time)
            direction = "Tx" if f.direction == "tx" else "Rx"
            id_str = f"{f.can_id:X}x" if f.is_extended else f"{f.can_id:X}"
            if f.is_fd:
                brs_flag = 1 if f.brs else 0
                lines.append(
                    f" {rel:10.6f} CANFD {ch_num} {direction} {id_str} 1 {brs_flag} {len(f.data)} {len(f.data)} {f.data_hex}"
                )
            else:
                lines.append(
                    f" {rel:10.6f} {ch_num} {id_str} {direction} d {len(f.data)} {f.data_hex}"
                )
        lines.append("End TriggerBlock")
        out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return out_path

    def bus_load(self) -> BusLoadStats:
        return self.port.bus_load()

    def rx_stats(self) -> RxQueueStats:
        return self.port.rx_stats()

    def close(self) -> None:
        self.restbus.stop_all()
        self._stop_evt.set()
        if self._thread.is_alive():
            self._thread.join(timeout=1.0)

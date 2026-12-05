"""Test-oriented UDS diagnostic client with fluent assertions, SecurityAccess, and TesterPresent."""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
import threading
from typing import Any, Callable, Iterator

from openbustest.driver import preset_rs as pr
from openbustest.driver import security

from .bench import EcuSpec, parse_hex_bytes, parse_int
from .transport import CanFrame, CanPort, LinPort, PeriodicHandle, UdsRawResponse


@dataclass(frozen=True)
class DtcEntry:
    code: str  # e.g. "P0100" / "U010087"
    raw_hex: str  # 3-byte hex e.g. "C10087"
    status: int

    @property
    def confirmed(self) -> bool:
        return bool(self.status & 0x08)

    @property
    def pending(self) -> bool:
        return bool(self.status & 0x04)

    @property
    def active(self) -> bool:
        return bool(self.status & 0x01)


def decode_dtc_code(b0: int, b1: int, b2: int) -> str:
    prefix = ("P", "C", "B", "U")[(b0 >> 6) & 0x03]
    d1 = (b0 >> 4) & 0x03
    d2 = b0 & 0x0F
    return f"{prefix}{d1}{d2:X}{b1:02X}{b2:02X}"


class UdsResponse:
    """Wrapper over UdsRawResponse with ergonomic payload helpers and chainable assertions."""

    def __init__(self, raw: UdsRawResponse, *, ecu_name: str = "") -> None:
        self.raw = raw
        self.ecu_name = ecu_name

    @property
    def request(self) -> bytes:
        return self.raw.request

    @property
    def response(self) -> bytes:
        return self.raw.response

    @property
    def outcome(self) -> str:
        return self.raw.outcome

    @property
    def elapsed_ms(self) -> float:
        return self.raw.elapsed_ms

    @property
    def ok(self) -> bool:
        return self.raw.ok

    @property
    def nrc(self) -> int | None:
        return self.raw.last_nrc

    @property
    def nrc_name(self) -> str | None:
        return self.raw.last_nrc_name

    @property
    def hex(self) -> str:
        return self.raw.response.hex(" ").upper()

    @property
    def request_hex(self) -> str:
        return self.raw.request.hex(" ").upper()

    @property
    def data(self) -> bytes:
        """Payload bytes after the positive response SID (or after 62 HH LL for ReadDID)."""
        resp = self.raw.response
        if not resp:
            return b""
        if resp[0] == 0x62 and len(resp) >= 3:
            return resp[3:]
        return resp[1:]

    @property
    def ascii(self) -> str:
        return self.data.decode("ascii", errors="replace").rstrip("\x00")

    def parse_dtcs(self) -> list[DtcEntry]:
        """Parse DTC list from a 0x59 0x02 (reportDTCByStatusMask) positive response."""
        resp = self.raw.response
        if len(resp) < 3 or resp[0] != 0x59:
            raise ValueError(f"Response {self.hex!r} is not a 0x59 ReadDTCInformation positive response")
        # Format: 59 <subfunc> <availMask> [DTC_H DTC_M DTC_L status]*
        body = resp[3:]
        entries: list[DtcEntry] = []
        for i in range(0, len(body) - (len(body) % 4), 4):
            b0, b1, b2, st = body[i], body[i + 1], body[i + 2], body[i + 3]
            entries.append(
                DtcEntry(
                    code=decode_dtc_code(b0, b1, b2),
                    raw_hex=f"{b0:02X}{b1:02X}{b2:02X}",
                    status=st,
                )
            )
        return entries

    def expect_positive(self) -> UdsResponse:
        if not self.ok:
            detail = (
                f"NRC 0x{self.nrc:02X} ({self.nrc_name or 'unknown'})"
                if self.nrc is not None
                else (self.raw.error or self.outcome)
            )
            raise AssertionError(
                f"UDS [{self.ecu_name}] expected positive response for [{self.request_hex}], "
                f"got {self.outcome} ({detail}), response=[{self.hex}]"
            )
        return self

    def expect_nrc(self, expected_nrc: int | None = None) -> UdsResponse:
        if self.outcome != "negative":
            raise AssertionError(
                f"UDS [{self.ecu_name}] expected negative response for [{self.request_hex}], "
                f"got {self.outcome}, response=[{self.hex}]"
            )
        if expected_nrc is not None and self.nrc != expected_nrc:
            exp_name = pr.UDS_NRC_NAMES.get(expected_nrc, "unknown")
            raise AssertionError(
                f"UDS [{self.ecu_name}] expected NRC 0x{expected_nrc:02X} ({exp_name}) for [{self.request_hex}], "
                f"got NRC 0x{self.nrc or 0:02X} ({self.nrc_name or 'unknown'})"
            )
        return self

    def expect_prefix(self, prefix: bytes | str) -> UdsResponse:
        expected = parse_hex_bytes(prefix)
        if not self.response.startswith(expected):
            raise AssertionError(
                f"UDS [{self.ecu_name}] expected response starting with [{expected.hex(' ').upper()}], "
                f"got [{self.hex}]"
            )
        return self

    def __repr__(self) -> str:
        return (
            f"UdsResponse(ecu={self.ecu_name!r}, outcome={self.outcome!r}, "
            f"req={self.request_hex!r}, resp={self.hex!r}, elapsed_ms={self.elapsed_ms:.1f})"
        )


class UdsClient:
    """High-level UDS diagnostic client bound to a configured ECU."""

    def __init__(
        self,
        ecu: EcuSpec,
        port: CanPort | LinPort,
        *,
        is_fd: bool = False,
        brs: bool = False,
        on_event: Callable[[str, str, dict[str, Any]], None] | None = None,
    ) -> None:
        self.ecu = ecu
        self.name = ecu.name
        self._port = port
        self._is_fd = is_fd
        self._brs = brs
        self._on_event = on_event
        self._tp_lock = threading.Lock()
        self._tp_periodic: PeriodicHandle | None = None
        self._tp_stop: threading.Event | None = None
        self._tp_thread: threading.Thread | None = None

        if ecu.tester_present_ms:
            self.start_tester_present(period_ms=ecu.tester_present_ms)

    def request(
        self,
        pdu: bytes | bytearray | str,
        *,
        functional: bool = False,
        p2_timeout_ms: int | None = None,
        p2_star_timeout_ms: int | None = None,
        total_timeout_ms: int | None = None,
    ) -> UdsResponse:
        raw_pdu = parse_hex_bytes(pdu)
        if not raw_pdu:
            raise ValueError("UDS request PDU cannot be empty")
        if self.ecu.protocol == "lin":
            raw_resp = self._port.uds_request(  # type: ignore[call-arg]
                raw_pdu,
                ecu=self.ecu,
                p2_timeout_ms=p2_timeout_ms,
                p2_star_timeout_ms=p2_star_timeout_ms,
                total_timeout_ms=total_timeout_ms,
            )
        else:
            raw_resp = self._port.uds_request(  # type: ignore[call-arg]
                raw_pdu,
                ecu=self.ecu,
                functional=functional,
                p2_timeout_ms=p2_timeout_ms,
                p2_star_timeout_ms=p2_star_timeout_ms,
                total_timeout_ms=total_timeout_ms,
            )
        resp = UdsResponse(raw_resp, ecu_name=self.name)
        if self._on_event:
            if resp.ok:
                summary = f"[{resp.request_hex}] -> [{resp.hex or resp.outcome}] ({resp.elapsed_ms:.1f} ms)"
            elif resp.nrc is not None:
                summary = f"[{resp.request_hex}] -> NRC 0x{resp.nrc:02X} ({resp.nrc_name or 'unknown'})"
            else:
                summary = f"[{resp.request_hex}] -> {resp.outcome} ({resp.raw.error or ''})"
            self._on_event(
                "uds.request",
                f"{self.name}: {summary}",
                {
                    "ecu": self.name,
                    "request": resp.request_hex,
                    "response": resp.hex,
                    "outcome": resp.outcome,
                    "nrc": resp.nrc,
                    "elapsed_ms": round(resp.elapsed_ms, 2),
                },
            )
        return resp

    def session(self, session_type: int, *, suppress_response: bool = False) -> UdsResponse:
        sub = (session_type & 0x7F) | (0x80 if suppress_response else 0x00)
        return self.request(bytes([0x10, sub]))

    def ecu_reset(self, reset_type: int = 0x01, *, suppress_response: bool = False) -> UdsResponse:
        sub = (reset_type & 0x7F) | (0x80 if suppress_response else 0x00)
        return self.request(bytes([0x11, sub]))

    def read_did(self, did: int | str) -> UdsResponse:
        did_val = parse_int(did)
        return self.request(bytes([0x22, (did_val >> 8) & 0xFF, did_val & 0xFF]))

    def write_did(self, did: int | str, data: bytes | bytearray | str) -> UdsResponse:
        did_val = parse_int(did)
        payload = parse_hex_bytes(data)
        return self.request(bytes([0x2E, (did_val >> 8) & 0xFF, did_val & 0xFF]) + payload)

    def clear_dtc(self, group: int = 0xFFFFFF) -> UdsResponse:
        return self.request(
            bytes([0x14, (group >> 16) & 0xFF, (group >> 8) & 0xFF, group & 0xFF])
        )

    def read_dtc(self, subfunction: int = 0x02, status_mask: int = 0xFF) -> UdsResponse:
        return self.request(bytes([0x19, subfunction & 0xFF, status_mask & 0xFF]))

    def routine_control(
        self,
        subfunction: int,
        routine_id: int | str,
        data: bytes | bytearray | str = b"",
    ) -> UdsResponse:
        rid = parse_int(routine_id)
        payload = parse_hex_bytes(data)
        return self.request(
            bytes([0x31, subfunction & 0xFF, (rid >> 8) & 0xFF, rid & 0xFF]) + payload
        )

    def tester_present(self, *, suppress_response: bool = True, functional: bool = False) -> UdsResponse:
        sub = 0x80 if suppress_response else 0x00
        return self.request(bytes([0x3E, sub]), functional=functional)

    def unlock(
        self,
        level: int = 1,
        *,
        key_fn: Callable[[bytes, int], bytes] | None = None,
        dll_path: str | None = None,
        variant: str = "",
    ) -> UdsResponse:
        """Perform UDS 0x27 SecurityAccess (RequestSeed -> compute key -> SendKey)."""
        if level < 1 or level > 0x7D or level % 2 == 0:
            raise ValueError(f"SecurityAccess seed level must be an odd integer in 1..0x7D, got {level}")

        seed_resp = self.request(bytes([0x27, level])).expect_positive()
        if len(seed_resp.response) < 2 or seed_resp.response[0] != 0x67 or seed_resp.response[1] != level:
            raise AssertionError(f"Unexpected SecurityAccess seed response: {seed_resp.hex}")

        seed = seed_resp.response[2:]
        if seed and all(b == 0 for b in seed):
            # ISO 14229: all-zero seed means security level is already unlocked.
            return seed_resp

        if key_fn is not None:
            key = bytes(key_fn(seed, level))
        else:
            eff_dll = dll_path or self.ecu.seckey_dll
            key = security.generate_key(
                seed,
                security_level=level,
                variant=variant,
                dll_path=eff_dll,
            )
        return self.request(bytes([0x27, level + 1]) + key).expect_positive()

    def start_tester_present(self, period_ms: int = 2000, *, functional: bool = True) -> None:
        """Start periodic 3E 80 TesterPresent keepalive."""
        with self._tp_lock:
            self._stop_tester_present_locked()
            if self.ecu.protocol == "can" and hasattr(self._port, "start_periodic"):
                can_id = self.ecu.functional_id if functional else self.ecu.physical_id
                pad = self.ecu.padding_byte & 0xFF
                payload = bytes([0x02, 0x3E, 0x80] + ([pad] * 5 if self.ecu.padding_enabled else []))
                frame = CanFrame(
                    can_id=can_id,
                    data=payload,
                    direction="tx",
                    is_fd=self._is_fd,
                    brs=self._brs,
                    is_extended=can_id > 0x7FF,
                )
                self._tp_periodic = self._port.start_periodic([frame], int(period_ms))  # type: ignore[union-attr]
            else:
                stop_evt = threading.Event()
                self._tp_stop = stop_evt

                def _loop() -> None:
                    while not stop_evt.wait(period_ms / 1000.0):
                        try:
                            self.tester_present(suppress_response=True, functional=functional)
                        except Exception:
                            pass

                t = threading.Thread(
                    target=_loop,
                    name=f"obt-tp-{self.name}",
                    daemon=True,
                )
                self._tp_thread = t
                t.start()

    def _stop_tester_present_locked(self) -> None:
        if self._tp_periodic is not None:
            try:
                self._tp_periodic.close()
            finally:
                self._tp_periodic = None
        if self._tp_stop is not None:
            self._tp_stop.set()
            self._tp_stop = None
        if self._tp_thread is not None:
            if self._tp_thread.is_alive():
                self._tp_thread.join(timeout=1.0)
            self._tp_thread = None

    def stop_tester_present(self) -> None:
        with self._tp_lock:
            self._stop_tester_present_locked()

    @contextmanager
    def keep_alive(self, period_ms: int = 2000, *, functional: bool = True) -> Iterator[UdsClient]:
        self.start_tester_present(period_ms=period_ms, functional=functional)
        try:
            yield self
        finally:
            self.stop_tester_present()

    def close(self) -> None:
        self.stop_tester_present()

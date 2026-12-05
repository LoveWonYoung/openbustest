"""Hardware transport abstraction and preset_rs ABI v12 implementation."""

from __future__ import annotations

from dataclasses import dataclass
import threading
from typing import Any, Protocol

from openbustest.driver import preset_rs as pr

from .bench import CanChannelSpec, EcuSpec, HardwareConfig, LinChannelSpec


@dataclass(frozen=True)
class CanFrame:
    can_id: int
    data: bytes
    direction: str = "rx"  # "rx" | "tx"
    is_fd: bool = False
    brs: bool = False
    is_extended: bool = False
    is_remote: bool = False
    esi: bool = False
    timestamp_us: int = 0
    sequence: int = 0
    transaction_id: int = 0
    host_time: float = 0.0

    @property
    def can_id_hex(self) -> str:
        width = 8 if self.is_extended else 3
        return f"0x{self.can_id:0{width}X}"

    @property
    def data_hex(self) -> str:
        return self.data.hex(" ").upper()


@dataclass(frozen=True)
class LinFrame:
    frame_id: int
    data: bytes
    direction: str = "rx"
    classic_checksum: bool = False
    checksum_known: bool = False
    timestamp_us: int = 0
    host_time: float = 0.0

    @property
    def frame_id_hex(self) -> str:
        return f"0x{self.frame_id:02X}"

    @property
    def data_hex(self) -> str:
        return self.data.hex(" ").upper()


@dataclass(frozen=True)
class UdsRawResponse:
    request: bytes
    response: bytes
    outcome: str  # positive | negative | suppressed_positive | timeout | cancelled | error
    elapsed_ms: float
    last_nrc: int | None = None
    last_nrc_name: str | None = None
    pending_count: int = 0
    timeout_kind: str | None = None
    error: str | None = None

    @property
    def ok(self) -> bool:
        return self.outcome in ("positive", "suppressed_positive")


@dataclass(frozen=True)
class BusLoadStats:
    load: float
    window_ns: int
    nominal_bitrate: int
    data_bitrate: int
    frame_count: int


@dataclass(frozen=True)
class RxQueueStats:
    received: int
    dropped: int
    queued: int
    capacity: int


class PeriodicHandle(Protocol):
    def cancel(self) -> None: ...
    def close(self) -> None: ...


class CanPort(Protocol):
    def write(
        self,
        can_id: int,
        data: bytes,
        *,
        is_fd: bool = False,
        brs: bool = False,
        is_extended: bool = False,
        is_remote: bool = False,
    ) -> None: ...

    def try_read_events(self, max_events: int = 256) -> list[CanFrame]: ...
    def start_periodic(self, frames: list[CanFrame], period_ms: int) -> PeriodicHandle: ...
    def uds_request(
        self,
        pdu: bytes,
        *,
        ecu: EcuSpec,
        functional: bool = False,
        p2_timeout_ms: int | None = None,
        p2_star_timeout_ms: int | None = None,
        total_timeout_ms: int | None = None,
    ) -> UdsRawResponse: ...
    def bus_load(self) -> BusLoadStats: ...
    def rx_stats(self) -> RxQueueStats: ...
    def close(self) -> None: ...


class LinPort(Protocol):
    def master_write(self, frame_id: int, data: bytes) -> None: ...
    def master_read(self, frame_id: int, timeout_ms: int = 100) -> LinFrame: ...
    def try_read(self, max_frames: int = 64) -> list[LinFrame]: ...
    def slave_set_response(
        self,
        frame_id: int,
        data: bytes,
        *,
        classic_checksum: bool = False,
        single_shot: bool = False,
    ) -> None: ...
    def slave_clear_response(self, frame_id: int) -> None: ...
    def wakeup(self) -> None: ...
    def uds_request(
        self,
        pdu: bytes,
        *,
        ecu: EcuSpec,
        p2_timeout_ms: int | None = None,
        p2_star_timeout_ms: int | None = None,
        total_timeout_ms: int | None = None,
    ) -> UdsRawResponse: ...
    def close(self) -> None: ...


class HardwareTransport(Protocol):
    def open_can(self, spec: CanChannelSpec) -> CanPort: ...
    def open_lin(self, spec: LinChannelSpec) -> LinPort: ...
    def start_native_log(self, name: str) -> None: ...
    def stop_native_log(self) -> None: ...
    def close(self) -> None: ...


# ---- preset_rs ABI v12 implementation ----

_OUTCOME_MAP = {
    pr.PRESET_OUTCOME_NONE: "none",
    pr.PRESET_OUTCOME_POSITIVE: "positive",
    pr.PRESET_OUTCOME_NEGATIVE: "negative",
    pr.PRESET_OUTCOME_SUPPRESSED_POSITIVE: "suppressed_positive",
    pr.PRESET_OUTCOME_CANCELLED: "cancelled",
    pr.PRESET_OUTCOME_TIMEOUT: "timeout",
    pr.PRESET_OUTCOME_ERROR: "error",
}

_TIMEOUT_KIND_MAP = {
    pr.PRESET_TIMEOUT_NONE: None,
    pr.PRESET_TIMEOUT_P2: "p2",
    pr.PRESET_TIMEOUT_P2_STAR: "p2_star",
    pr.PRESET_TIMEOUT_TOTAL: "total",
    pr.PRESET_TIMEOUT_N_BS: "n_bs",
    pr.PRESET_TIMEOUT_N_CR: "n_cr",
}

_LIN_PROTO_MAP = {
    "1.3": pr.PRESET_LIN_PROTOCOL_13,
    "2.0": pr.PRESET_LIN_PROTOCOL_20,
    "2.1": pr.PRESET_LIN_PROTOCOL_21,
}

_TOOMOSS_POWER_MAP = {
    "0v": pr.PRESET_TOOMOSS_LIN_POWER_0V,
    "off": pr.PRESET_TOOMOSS_LIN_POWER_0V,
    "5v": pr.PRESET_TOOMOSS_LIN_POWER_5V,
    "12v": pr.PRESET_TOOMOSS_LIN_POWER_12V,
}


def _to_uds_raw_response(pdu: bytes, info: Any, response: bytes, error_text: str | None = None) -> UdsRawResponse:
    outcome = _OUTCOME_MAP.get(int(info.outcome), "error")
    nrc = int(info.last_nrc) if getattr(info, "last_nrc", 0) else None
    return UdsRawResponse(
        request=pdu,
        response=response,
        outcome=outcome,
        elapsed_ms=float(info.elapsed_us) / 1000.0,
        last_nrc=nrc,
        last_nrc_name=pr.UDS_NRC_NAMES.get(nrc) if nrc is not None else None,
        pending_count=int(getattr(info, "pending_count", 0)),
        timeout_kind=_TIMEOUT_KIND_MAP.get(int(getattr(info, "timeout_kind", 0))),
        error=error_text,
    )


class _PresetPeriodicHandle:
    def __init__(self, handle: Any) -> None:
        self._handle = handle
        self._closed = False
        self._lock = threading.Lock()

    def cancel(self) -> None:
        with self._lock:
            if not self._closed and self._handle:
                pr.can_periodic_cancel(self._handle)

    def close(self) -> None:
        with self._lock:
            if not self._closed and self._handle:
                try:
                    pr.can_periodic_cancel(self._handle)
                except Exception:
                    pass
                try:
                    pr.can_periodic_close(self._handle)
                finally:
                    self._handle = None
                    self._closed = True


class _PresetCanPort:
    def __init__(self, rt: Any, observer: Any) -> None:
        self._rt = rt
        self._observer = observer
        self._closed = False
        self._lock = threading.Lock()

    def write(
        self,
        can_id: int,
        data: bytes,
        *,
        is_fd: bool = False,
        brs: bool = False,
        is_extended: bool = False,
        is_remote: bool = False,
    ) -> None:
        frame = pr.make_can_frame(
            can_id,
            data,
            is_fd=is_fd,
            brs=brs,
            is_extended=is_extended,
            is_remote=is_remote,
        )
        pr.can_runtime_write_ex(self._rt, frame)

    def try_read_events(self, max_events: int = 256) -> list[CanFrame]:
        if self._closed or not self._observer:
            return []
        events = pr.can_observer_try_read(self._observer, max_events=max_events)
        out: list[CanFrame] = []
        for ev in events:
            f = ev.frame
            out.append(
                CanFrame(
                    can_id=int(f.id),
                    data=f.payload,
                    direction="tx" if int(f.direction) == pr.PRESET_CAN_DIRECTION_TX else "rx",
                    is_fd=bool(f.is_fd),
                    brs=bool(f.brs),
                    is_extended=bool(f.is_extended),
                    is_remote=bool(f.is_remote),
                    esi=bool(f.esi),
                    timestamp_us=int(f.timestamp_us),
                    sequence=int(ev.sequence),
                    transaction_id=int(ev.transaction_id),
                )
            )
        return out

    def start_periodic(self, frames: list[CanFrame], period_ms: int) -> PeriodicHandle:
        native_frames = [
            pr.make_can_frame(
                f.can_id,
                f.data,
                is_fd=f.is_fd,
                brs=f.brs,
                is_extended=f.is_extended,
                is_remote=f.is_remote,
            )
            for f in frames
        ]
        handle = pr.can_periodic_start(self._rt, native_frames, int(period_ms))
        return _PresetPeriodicHandle(handle)

    def uds_request(
        self,
        pdu: bytes,
        *,
        ecu: EcuSpec,
        functional: bool = False,
        p2_timeout_ms: int | None = None,
        p2_star_timeout_ms: int | None = None,
        total_timeout_ms: int | None = None,
    ) -> UdsRawResponse:
        cfg = pr.can_diag_config(
            physical_id=ecu.physical_id,
            response_id=ecu.response_id,
            functional_id=ecu.functional_id,
            addressing=pr.PRESET_ADDRESS_FUNCTIONAL if functional else pr.PRESET_ADDRESS_PHYSICAL,
            padding_enabled=ecu.padding_enabled,
            padding_byte=ecu.padding_byte,
            block_size=ecu.block_size,
            st_min_ms=ecu.st_min_ms,
            n_bs_ms=ecu.n_bs_ms,
            n_cr_ms=ecu.n_cr_ms,
        )
        p2 = p2_timeout_ms or ecu.p2_timeout_ms
        p2_star = p2_star_timeout_ms or ecu.p2_star_timeout_ms
        total = total_timeout_ms or ecu.total_timeout_ms
        timeouts = pr.request_timeouts(p2_ms=p2, p2_star_ms=p2_star, total_ms=total)
        wait_ms = max(total + 5000, 1000)
        try:
            info, resp = pr.uds_request(self._rt, cfg, timeouts, pdu, wait_ms=wait_ms)
            return _to_uds_raw_response(pdu, info, resp)
        except pr.PresetError as exc:
            info = getattr(exc, "request_info", None)
            resp = getattr(exc, "response", b"")
            if info is not None:
                return _to_uds_raw_response(pdu, info, resp, error_text=str(exc))
            return UdsRawResponse(
                request=pdu,
                response=resp,
                outcome="error",
                elapsed_ms=0.0,
                error=str(exc),
            )

    def bus_load(self) -> BusLoadStats:
        bl = pr.can_runtime_get_bus_load(self._rt)
        return BusLoadStats(
            load=float(bl.load),
            window_ns=int(bl.window_ns),
            nominal_bitrate=int(bl.nominal_bitrate),
            data_bitrate=int(bl.data_bitrate),
            frame_count=int(bl.frame_count),
        )

    def rx_stats(self) -> RxQueueStats:
        st = pr.can_observer_get_stats(self._observer)
        return RxQueueStats(
            received=int(st.received),
            dropped=int(st.dropped),
            queued=int(st.queued),
            capacity=int(st.capacity),
        )

    def close(self) -> None:
        with self._lock:
            if self._closed:
                return
            self._closed = True
            if self._observer:
                try:
                    pr.can_observer_close(self._observer)
                finally:
                    self._observer = None
            if self._rt:
                try:
                    pr.can_runtime_shutdown(self._rt)
                finally:
                    self._rt = None


class _PresetLinPort:
    def __init__(self, dev: Any, channel: int, backend: str) -> None:
        self._dev = dev
        self._channel = channel
        self._backend = backend
        self._uds_clients: dict[int, Any] = {}
        self._lock = threading.Lock()
        self._closed = False

    def master_write(self, frame_id: int, data: bytes) -> None:
        pr.lin_master_write(self._dev, self._channel, frame_id, data)

    def master_read(self, frame_id: int, timeout_ms: int = 100) -> LinFrame:
        f = pr.lin_master_read(self._dev, self._channel, frame_id, timeout_ms)
        return LinFrame(
            frame_id=int(f.frame_id),
            data=f.payload,
            direction="rx",
            classic_checksum=bool(f.classic_checksum),
            checksum_known=bool(f.checksum_known),
            timestamp_us=int(f.timestamp_us),
        )

    def try_read(self, max_frames: int = 64) -> list[LinFrame]:
        if self._backend != "toomoss":
            return []
        frames = pr.toomoss_lin_try_read(self._dev, self._channel, max_frames=max_frames)
        return [
            LinFrame(
                frame_id=int(f.frame_id),
                data=f.payload,
                direction="rx",
                classic_checksum=bool(f.classic_checksum),
                checksum_known=bool(f.checksum_known),
                timestamp_us=int(f.timestamp_us),
            )
            for f in frames
        ]

    def slave_set_response(
        self,
        frame_id: int,
        data: bytes,
        *,
        classic_checksum: bool = False,
        single_shot: bool = False,
    ) -> None:
        pr.lin_slave_set_response(
            self._dev,
            self._channel,
            frame_id,
            data,
            classic_checksum=classic_checksum,
            single_shot=single_shot,
        )

    def slave_clear_response(self, frame_id: int) -> None:
        pr.lin_slave_clear_response(self._dev, self._channel, frame_id)

    def wakeup(self) -> None:
        pr.lin_wakeup(self._dev, self._channel)

    def _get_uds_client(self, nad: int) -> Any:
        with self._lock:
            client = self._uds_clients.get(nad)
            if client is None:
                client = pr.lin_uds_client_new(self._dev, self._channel, nad)
                self._uds_clients[nad] = client
            return client

    def uds_request(
        self,
        pdu: bytes,
        *,
        ecu: EcuSpec,
        p2_timeout_ms: int | None = None,
        p2_star_timeout_ms: int | None = None,
        total_timeout_ms: int | None = None,
    ) -> UdsRawResponse:
        client = self._get_uds_client(ecu.nad)
        p2 = p2_timeout_ms or ecu.p2_timeout_ms
        p2_star = p2_star_timeout_ms or ecu.p2_star_timeout_ms
        total = total_timeout_ms or ecu.total_timeout_ms
        timeouts = pr.request_timeouts(p2_ms=p2, p2_star_ms=p2_star, total_ms=total)
        wait_ms = max(total + 5000, 1000)
        try:
            info, resp = pr.lin_uds_request(client, timeouts, pdu, wait_ms=wait_ms)
            return _to_uds_raw_response(pdu, info, resp)
        except pr.PresetError as exc:
            info = getattr(exc, "request_info", None)
            resp = getattr(exc, "response", b"")
            if info is not None:
                return _to_uds_raw_response(pdu, info, resp, error_text=str(exc))
            return UdsRawResponse(
                request=pdu,
                response=resp,
                outcome="error",
                elapsed_ms=0.0,
                error=str(exc),
            )

    def close(self) -> None:
        with self._lock:
            if self._closed:
                return
            self._closed = True
            for client in list(self._uds_clients.values()):
                try:
                    pr.lin_uds_client_close(client)
                except Exception:
                    pass
            self._uds_clients.clear()


class PresetTransport:
    """Real hardware transport backed by preset_rs ABI v12."""

    def __init__(self, hardware: HardwareConfig) -> None:
        self.hardware = hardware
        self._devices: dict[str, Any] = {}
        self._ports: list[Any] = []
        self._lock = threading.Lock()
        self._log_active = False

    def _ensure_loaded(self) -> None:
        pr.load(self.hardware.dll_path)

    def _get_or_open_device(self, backend: str) -> tuple[Any, str]:
        self._ensure_loaded()
        b = backend.strip().lower()
        with self._lock:
            if b in self._devices:
                return self._devices[b], b

            if b == "toomoss":
                dev = pr.toomoss_open()
                if self.hardware.toomoss_model:
                    try:
                        pr.toomoss_set_device_model(dev, self.hardware.toomoss_model)
                    except RuntimeError:
                        pass
                self._devices[b] = dev
                return dev, b
            if b == "pcan":
                dev = pr.pcan_open()
                self._devices[b] = dev
                return dev, b
            if b == "tsmaster":
                dev = pr.tsmaster_open()
                self._devices[b] = dev
                return dev, b
            if b == "vector":
                dev = pr.vector_open()
                self._devices[b] = dev
                return dev, b
            raise ValueError(f"Unsupported backend for explicit device open: {backend!r}")

    def _fill_can_channel_config(self, cfg_can: Any, spec: CanChannelSpec) -> None:
        cfg_can.is_fd = int(bool(spec.is_fd))
        cfg_can.brs = int(bool(spec.brs))
        cfg_can.nominal_bitrate = int(spec.nominal_bitrate)
        cfg_can.data_bitrate = int(spec.data_bitrate)

    def open_can(self, spec: CanChannelSpec) -> CanPort:
        self._ensure_loaded()
        backend = (spec.backend or self.hardware.backend).strip().lower()

        if backend == "auto":
            cfg = pr.auto_default_config()
            cfg.channel = spec.channel
            self._fill_can_channel_config(cfg.can, spec)
            dev = pr.auto_open(cfg)
            detected_id = pr.device_get_backend(dev)
            key = f"auto:{detected_id}"
            with self._lock:
                self._devices[key] = dev
        else:
            dev, _ = self._get_or_open_device(backend)
            if backend == "toomoss":
                cfg = pr.toomoss_default_config()
                cfg.channel = spec.channel
                self._fill_can_channel_config(cfg.can, spec)
                timing = None
                if spec.is_fd:
                    try:
                        timing = pr.toomoss_default_fd_timing_for_model(self.hardware.toomoss_model)
                    except RuntimeError:
                        timing = pr.toomoss_default_fd_timing()
                pr.toomoss_can_init(dev, cfg, timing)
            elif backend == "pcan":
                cfg = pr.pcan_default_config()
                cfg.channel = spec.channel
                self._fill_can_channel_config(cfg.can, spec)
                timing = pr.pcan_default_fd_timing() if spec.is_fd else None
                pr.pcan_can_init(dev, cfg, timing)
            elif backend == "tsmaster":
                cfg = pr.tsmaster_default_config()
                cfg.application_channel = spec.channel
                cfg.hardware_channel = spec.hw_channel if spec.hw_channel is not None else spec.channel
                cfg.hardware_index = self.hardware.tsmaster_hw_index
                cfg.device_type = self.hardware.tsmaster_device_type
                self._fill_can_channel_config(cfg.can, spec)
                pr.tsmaster_can_init(dev, cfg)
            elif backend == "vector":
                cfg = pr.vector_default_config()
                cfg.application_channel = spec.channel
                cfg.hardware_type = self.hardware.vector_hw_type
                cfg.hardware_index = self.hardware.vector_hw_index
                cfg.hardware_channel = spec.hw_channel if spec.hw_channel is not None else spec.channel
                self._fill_can_channel_config(cfg.can, spec)
                pr.vector_can_init(dev, cfg)
            else:
                raise ValueError(f"Unsupported CAN backend: {backend!r}")

        rt = pr.can_runtime_new(dev, spec.channel)
        obs = pr.can_observer_new(rt, capacity=spec.observer_capacity, rx=True, tx=True)
        port = _PresetCanPort(rt, obs)
        with self._lock:
            self._ports.append(port)
        return port

    def open_lin(self, spec: LinChannelSpec) -> LinPort:
        self._ensure_loaded()
        backend = (spec.backend or self.hardware.backend).strip().lower()
        if backend == "auto":
            backend = "toomoss"
        dev, _ = self._get_or_open_device(backend)

        if backend == "toomoss":
            cfg = pr.toomoss_lin_default_config()
            cfg.channel = spec.channel
            cfg.master_mode = int(bool(spec.master))
            cfg.baudrate = int(spec.baudrate)
            pr.toomoss_lin_init(dev, cfg)
            if spec.power is not None:
                pwr = _TOOMOSS_POWER_MAP.get(spec.power.lower())
                if pwr is None:
                    raise ValueError(f"Invalid Toomoss LIN power {spec.power!r}; expected 0v/5v/12v")
                pr.toomoss_lin_set_power(dev, spec.channel, pwr)
        elif backend == "pcan":
            cfg = pr.pcan_lin_default_config()
            cfg.channel = spec.channel
            cfg.baudrate = int(spec.baudrate)
            pr.pcan_lin_init(dev, cfg, slave=not spec.master)
        elif backend == "tsmaster":
            cfg = pr.tsmaster_lin_default_config()
            cfg.application_channel = spec.channel
            cfg.hardware_channel = spec.hw_channel if spec.hw_channel is not None else spec.channel
            cfg.hardware_index = self.hardware.tsmaster_hw_index
            cfg.device_type = self.hardware.tsmaster_device_type
            cfg.protocol = _LIN_PROTO_MAP.get(spec.protocol, pr.PRESET_LIN_PROTOCOL_21)
            cfg.baudrate = int(spec.baudrate)
            pr.tsmaster_lin_init(dev, cfg, slave=not spec.master)
        elif backend == "vector":
            cfg = pr.vector_lin_default_config()
            cfg.application_channel = spec.channel
            cfg.hardware_type = self.hardware.vector_hw_type
            cfg.hardware_index = self.hardware.vector_hw_index
            cfg.hardware_channel = spec.hw_channel if spec.hw_channel is not None else spec.channel
            cfg.baudrate = int(spec.baudrate)
            pr.vector_lin_init(dev, cfg, slave=not spec.master)
        else:
            raise ValueError(f"Unsupported LIN backend: {backend!r}")

        port = _PresetLinPort(dev, spec.channel, backend)
        with self._lock:
            self._ports.append(port)
        return port

    def start_native_log(self, name: str) -> None:
        self._ensure_loaded()
        pr.log_init(name)
        self._log_active = True

    def stop_native_log(self) -> None:
        if self._log_active:
            try:
                pr.log_shutdown()
            finally:
                self._log_active = False

    def close(self) -> None:
        with self._lock:
            ports = list(self._ports)
            self._ports.clear()
            devices = list(self._devices.values())
            self._devices.clear()

        for port in reversed(ports):
            try:
                port.close()
            except Exception:
                pass
        for dev in reversed(devices):
            try:
                pr.device_close(dev)
            except Exception:
                pass
        self.stop_native_log()

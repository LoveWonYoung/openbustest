"""Bench configuration (bench.yaml) and shared hardware/runtime definitions."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml


def parse_int(value: int | str) -> int:
    """Parse decimal int or hex string (e.g. '0x7E0', 2016) into int."""
    if isinstance(value, bool):
        raise ValueError(f"Expected int or hex string, got bool: {value!r}")
    if isinstance(value, int):
        return value
    text = str(value).strip()
    if not text:
        raise ValueError("Empty integer value")
    return int(text, 0)


def parse_hex_bytes(payload: bytes | bytearray | str) -> bytes:
    """Parse bytes or flexible hex string ('22 F1 90', '0x22,0xF1,0x90', '22F190')."""
    if isinstance(payload, (bytes, bytearray)):
        return bytes(payload)
    cleaned = str(payload).strip()
    if not cleaned:
        return b""
    tokens = cleaned.replace(",", " ").replace(";", " ").split()
    if len(tokens) == 1 and not tokens[0].lower().startswith("0x") and len(tokens[0]) > 2:
        raw = tokens[0]
        if len(raw) % 2 != 0:
            raise ValueError(f"Odd-length hex string: {payload!r}")
        return bytes.fromhex(raw)
    out = bytearray()
    for tok in tokens:
        t = tok.strip()
        if t.lower().startswith("0x"):
            t = t[2:]
        if not t or len(t) > 2:
            if len(t) % 2 == 0:
                out.extend(bytes.fromhex(t))
                continue
            raise ValueError(f"Invalid hex token {tok!r} in {payload!r}")
        out.append(int(t, 16))
    return bytes(out)


@dataclass(frozen=True)
class HardwareConfig:
    backend: str = "auto"  # auto | toomoss | pcan | tsmaster | vector | mock
    toomoss_model: int = 504  # 403 | 504 | 505
    tsmaster_device_type: int = 11  # TC1016 default
    tsmaster_hw_index: int = 0
    vector_hw_type: int = -1  # ANY
    vector_hw_index: int = 0
    dll_path: str | None = None


@dataclass(frozen=True)
class RestbusFrameSpec:
    message: str | int
    period_ms: int
    signals: dict[str, Any] = field(default_factory=dict)
    is_fd: bool | None = None
    brs: bool | None = None
    padding: bool = False


@dataclass(frozen=True)
class CanChannelSpec:
    name: str
    channel: int = 0
    hw_channel: int | None = None  # TSMaster/Vector physical port if different
    is_fd: bool = False
    brs: bool = False
    nominal_bitrate: int = 500_000
    data_bitrate: int = 2_000_000
    dbc: str | None = None
    dbc_encoding: str | None = None
    backend: str | None = None  # optional per-channel backend override
    observer_capacity: int = 8192
    restbus: list[RestbusFrameSpec] = field(default_factory=list)


@dataclass(frozen=True)
class LinChannelSpec:
    name: str
    channel: int = 0
    hw_channel: int | None = None
    baudrate: int = 19200
    master: bool = True
    protocol: str = "2.1"  # 1.3 | 2.0 | 2.1
    power: str | None = None  # toomoss: 0v | 5v | 12v
    ldf: str | None = None
    ldf_encoding: str | None = None
    backend: str | None = None


@dataclass(frozen=True)
class EcuSpec:
    name: str
    channel: str
    protocol: str = "can"  # can | lin
    physical_id: int = 0x7E0
    response_id: int = 0x7E8
    functional_id: int = 0x7DF
    nad: int = 0x01  # LIN UDS NAD
    p2_timeout_ms: int = 1000
    p2_star_timeout_ms: int = 5000
    total_timeout_ms: int = 30000
    n_bs_ms: int = 1000
    n_cr_ms: int = 1000
    st_min_ms: int = 20
    block_size: int = 0
    padding_enabled: bool = True
    padding_byte: int = 0xAA
    seckey_dll: str | None = None
    tester_present_ms: int | None = None  # auto 3E 80 keepalive period if set


@dataclass(frozen=True)
class BenchConfig:
    name: str = "default"
    hardware: HardwareConfig = field(default_factory=HardwareConfig)
    can_channels: dict[str, CanChannelSpec] = field(default_factory=dict)
    lin_channels: dict[str, LinChannelSpec] = field(default_factory=dict)
    ecus: dict[str, EcuSpec] = field(default_factory=dict)
    source_path: Path | None = None
    log_dir: str | None = None

    @classmethod
    def from_dict(cls, data: dict[str, Any], *, base_dir: Path | None = None, source_path: Path | None = None) -> BenchConfig:
        if not isinstance(data, dict):
            raise ValueError("Bench config root must be a YAML mapping")

        def _resolve_rel(p: str | None) -> str | None:
            if not p:
                return None
            path = Path(p).expanduser()
            if not path.is_absolute() and base_dir is not None:
                path = (base_dir / path).resolve()
            return str(path)

        hw_raw = data.get("hardware") or {}
        hardware = HardwareConfig(
            backend=str(hw_raw.get("backend", "auto")).strip().lower(),
            toomoss_model=int(hw_raw.get("toomoss_model", hw_raw.get("model", 504))),
            tsmaster_device_type=int(hw_raw.get("tsmaster_device_type", 11)),
            tsmaster_hw_index=int(hw_raw.get("tsmaster_hw_index", 0)),
            vector_hw_type=int(hw_raw.get("vector_hw_type", -1)),
            vector_hw_index=int(hw_raw.get("vector_hw_index", 0)),
            dll_path=_resolve_rel(hw_raw.get("dll_path")),
        )

        can_channels: dict[str, CanChannelSpec] = {}
        lin_channels: dict[str, LinChannelSpec] = {}

        channels_raw = data.get("channels") or {}
        if not isinstance(channels_raw, dict):
            raise ValueError("'channels' must be a mapping of channel_name -> config")

        for ch_name, ch_cfg in channels_raw.items():
            if not isinstance(ch_cfg, dict):
                raise ValueError(f"Channel {ch_name!r} config must be a mapping")
            ch_type = str(ch_cfg.get("type", "can")).strip().lower()
            if ch_type in ("can", "canfd", "can-fd"):
                is_fd = bool(ch_cfg.get("is_fd", ch_cfg.get("fd", ch_type != "can")))
                brs = bool(ch_cfg.get("brs", is_fd))
                rb_specs: list[RestbusFrameSpec] = []
                for rb in ch_cfg.get("restbus") or []:
                    rb_specs.append(
                        RestbusFrameSpec(
                            message=rb["message"],
                            period_ms=int(rb.get("period_ms", 100)),
                            signals=dict(rb.get("signals") or {}),
                            is_fd=rb.get("is_fd"),
                            brs=rb.get("brs"),
                            padding=bool(rb.get("padding", False)),
                        )
                    )
                can_channels[ch_name] = CanChannelSpec(
                    name=ch_name,
                    channel=int(ch_cfg.get("channel", 0)),
                    hw_channel=int(ch_cfg["hw_channel"]) if ch_cfg.get("hw_channel") is not None else None,
                    is_fd=is_fd,
                    brs=brs,
                    nominal_bitrate=int(ch_cfg.get("nominal_bitrate", ch_cfg.get("bitrate", 500_000))),
                    data_bitrate=int(ch_cfg.get("data_bitrate", 2_000_000)),
                    dbc=_resolve_rel(ch_cfg.get("dbc")),
                    dbc_encoding=ch_cfg.get("dbc_encoding"),
                    backend=str(ch_cfg["backend"]).strip().lower() if ch_cfg.get("backend") else None,
                    observer_capacity=int(ch_cfg.get("observer_capacity", 8192)),
                    restbus=rb_specs,
                )
            elif ch_type == "lin":
                lin_channels[ch_name] = LinChannelSpec(
                    name=ch_name,
                    channel=int(ch_cfg.get("channel", 0)),
                    hw_channel=int(ch_cfg["hw_channel"]) if ch_cfg.get("hw_channel") is not None else None,
                    baudrate=int(ch_cfg.get("baudrate", 19200)),
                    master=bool(ch_cfg.get("master", True)),
                    protocol=str(ch_cfg.get("protocol", "2.1")),
                    power=str(ch_cfg["power"]).strip().lower() if ch_cfg.get("power") is not None else None,
                    ldf=_resolve_rel(ch_cfg.get("ldf")),
                    ldf_encoding=ch_cfg.get("ldf_encoding"),
                    backend=str(ch_cfg["backend"]).strip().lower() if ch_cfg.get("backend") else None,
                )
            else:
                raise ValueError(f"Unsupported channel type {ch_type!r} for channel {ch_name!r}")

        ecus: dict[str, EcuSpec] = {}
        ecus_raw = data.get("ecus") or {}
        if not isinstance(ecus_raw, dict):
            raise ValueError("'ecus' must be a mapping of ecu_name -> config")

        for ecu_name, ecu_cfg in ecus_raw.items():
            if not isinstance(ecu_cfg, dict):
                raise ValueError(f"ECU {ecu_name!r} config must be a mapping")
            ch_ref = str(ecu_cfg.get("channel", "")).strip()
            if not ch_ref:
                raise ValueError(f"ECU {ecu_name!r} must specify 'channel'")
            if ch_ref in can_channels:
                inferred_proto = "can"
            elif ch_ref in lin_channels:
                inferred_proto = "lin"
            else:
                raise ValueError(f"ECU {ecu_name!r} references unknown channel {ch_ref!r}")
            proto = str(ecu_cfg.get("protocol", inferred_proto)).strip().lower()
            ecus[ecu_name] = EcuSpec(
                name=ecu_name,
                channel=ch_ref,
                protocol=proto,
                physical_id=parse_int(ecu_cfg.get("physical_id", 0x7E0)),
                response_id=parse_int(ecu_cfg.get("response_id", 0x7E8)),
                functional_id=parse_int(ecu_cfg.get("functional_id", 0x7DF)),
                nad=parse_int(ecu_cfg.get("nad", 0x01)),
                p2_timeout_ms=int(ecu_cfg.get("p2_timeout_ms", 1000)),
                p2_star_timeout_ms=int(ecu_cfg.get("p2_star_timeout_ms", 5000)),
                total_timeout_ms=int(ecu_cfg.get("total_timeout_ms", 30000)),
                n_bs_ms=int(ecu_cfg.get("n_bs_ms", 1000)),
                n_cr_ms=int(ecu_cfg.get("n_cr_ms", 1000)),
                st_min_ms=int(ecu_cfg.get("st_min_ms", 20)),
                block_size=int(ecu_cfg.get("block_size", 0)),
                padding_enabled=bool(ecu_cfg.get("padding_enabled", True)),
                padding_byte=parse_int(ecu_cfg.get("padding_byte", 0xAA)),
                seckey_dll=_resolve_rel(ecu_cfg.get("seckey_dll")),
                tester_present_ms=(
                    int(ecu_cfg["tester_present_ms"])
                    if ecu_cfg.get("tester_present_ms") is not None
                    else None
                ),
            )

        return cls(
            name=str(data.get("name", source_path.stem if source_path else "default")),
            hardware=hardware,
            can_channels=can_channels,
            lin_channels=lin_channels,
            ecus=ecus,
            source_path=source_path,
            log_dir=_resolve_rel(data.get("log_dir")),
        )

    @classmethod
    def from_file(cls, path: str | Path) -> BenchConfig:
        resolved = Path(path).expanduser().resolve()
        if not resolved.is_file():
            raise FileNotFoundError(f"Bench config file not found: {resolved}")
        raw = yaml.safe_load(resolved.read_text(encoding="utf-8")) or {}
        return cls.from_dict(raw, base_dir=resolved.parent, source_path=resolved)

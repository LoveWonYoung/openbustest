"""Top-level Bench runtime managing hardware sessions, channels, databases, and ECU clients."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable

from openbustest.db.dbc import DbcDatabase
from openbustest.db.ldf import LdfDatabase

from .bench import BenchConfig
from .can_bus import CanBus
from .lin_bus import LinBus
from .transport import HardwareTransport, PresetTransport
from .uds import UdsClient


class Bench:
    """Live test bench owning opened CAN/LIN channels, databases, and UDS clients."""

    def __init__(
        self,
        config: BenchConfig,
        *,
        transport: HardwareTransport | None = None,
        on_event: Callable[[str, str, dict[str, Any]], None] | None = None,
        auto_open: bool = True,
    ) -> None:
        self.config = config
        self._transport: HardwareTransport = transport or PresetTransport(config.hardware)
        self._on_event = on_event
        self._opened = False
        self._closed = False

        self.can_buses: dict[str, CanBus] = {}
        self.lin_buses: dict[str, LinBus] = {}
        self.uds_clients: dict[str, UdsClient] = {}
        self.databases: dict[str, DbcDatabase | LdfDatabase] = {}

        if auto_open:
            self.open()

    @classmethod
    def from_file(
        cls,
        path: str | Path,
        *,
        transport: HardwareTransport | None = None,
        on_event: Callable[[str, str, dict[str, Any]], None] | None = None,
        auto_open: bool = True,
    ) -> Bench:
        cfg = BenchConfig.from_file(path)
        return cls(cfg, transport=transport, on_event=on_event, auto_open=auto_open)

    def set_event_hook(self, hook: Callable[[str, str, dict[str, Any]], None] | None) -> None:
        """Attach or detach an event recorder (used by the pytest runner per test case)."""
        self._on_event = hook
        for bus in self.can_buses.values():
            bus._on_event = hook
            bus.restbus._on_event = hook
        for bus in self.lin_buses.values():
            bus._on_event = hook
        for client in self.uds_clients.values():
            client._on_event = hook

    def open(self) -> Bench:
        if self._opened:
            return self
        try:
            for ch_name, spec in self.config.can_channels.items():
                db = DbcDatabase(spec.dbc, encoding=spec.dbc_encoding) if spec.dbc else None
                if db is not None:
                    self.databases[ch_name] = db
                port = self._transport.open_can(spec)
                self.can_buses[ch_name] = CanBus(spec, port, db, on_event=self._on_event)

            for ch_name, spec in self.config.lin_channels.items():
                db = LdfDatabase(spec.ldf, encoding=spec.ldf_encoding) if spec.ldf else None
                if db is not None:
                    self.databases[ch_name] = db
                port = self._transport.open_lin(spec)
                self.lin_buses[ch_name] = LinBus(spec, port, db, on_event=self._on_event)

            for ecu_name, ecu_spec in self.config.ecus.items():
                if ecu_spec.protocol == "lin":
                    lin_bus = self.lin_buses[ecu_spec.channel]
                    self.uds_clients[ecu_name] = UdsClient(
                        ecu_spec,
                        lin_bus.port,
                        on_event=self._on_event,
                    )
                else:
                    can_bus = self.can_buses[ecu_spec.channel]
                    self.uds_clients[ecu_name] = UdsClient(
                        ecu_spec,
                        can_bus.port,
                        is_fd=can_bus.spec.is_fd,
                        brs=can_bus.spec.brs,
                        on_event=self._on_event,
                    )
            self._opened = True
            return self
        except Exception:
            self.close()
            raise

    def can(self, name: str | None = None) -> CanBus:
        if name is None:
            if len(self.can_buses) == 1:
                return next(iter(self.can_buses.values()))
            raise ValueError(
                f"Specify CAN channel name (available: {list(self.can_buses.keys())})"
            )
        if name not in self.can_buses:
            raise KeyError(f"Unknown CAN channel {name!r} (available: {list(self.can_buses.keys())})")
        return self.can_buses[name]

    def lin(self, name: str | None = None) -> LinBus:
        if name is None:
            if len(self.lin_buses) == 1:
                return next(iter(self.lin_buses.values()))
            raise ValueError(
                f"Specify LIN channel name (available: {list(self.lin_buses.keys())})"
            )
        if name not in self.lin_buses:
            raise KeyError(f"Unknown LIN channel {name!r} (available: {list(self.lin_buses.keys())})")
        return self.lin_buses[name]

    def uds(self, ecu: str | None = None) -> UdsClient:
        if ecu is None:
            if len(self.uds_clients) == 1:
                return next(iter(self.uds_clients.values()))
            raise ValueError(
                f"Specify ECU name (available: {list(self.uds_clients.keys())})"
            )
        if ecu not in self.uds_clients:
            raise KeyError(f"Unknown ECU {ecu!r} (available: {list(self.uds_clients.keys())})")
        return self.uds_clients[ecu]

    def snapshot_all_frames(
        self,
        *,
        window_s: float = 3.0,
        around_time: float | None = None,
        max_frames_per_channel: int = 120,
    ) -> dict[str, list[dict[str, Any]]]:
        snapshots: dict[str, list[dict[str, Any]]] = {}
        for name, bus in self.can_buses.items():
            frames = bus.snapshot_frames(
                window_s=window_s,
                around_time=around_time,
                max_frames=max_frames_per_channel,
            )
            if frames:
                snapshots[name] = frames
        for name, bus in self.lin_buses.items():
            frames = bus.snapshot_frames(
                window_s=window_s,
                around_time=around_time,
                max_frames=max_frames_per_channel,
            )
            if frames:
                snapshots[name] = frames
        return snapshots

    def export_traces(self, output_dir: str | Path) -> list[Path]:
        out_dir = Path(output_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        written: list[Path] = []
        for name, bus in self.can_buses.items():
            written.append(bus.export_asc(out_dir / f"{name}.asc"))
        return written

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        for client in list(self.uds_clients.values()):
            try:
                client.close()
            except Exception:
                pass
        self.uds_clients.clear()

        for bus in list(self.can_buses.values()):
            try:
                bus.close()
            except Exception:
                pass
        self.can_buses.clear()

        for bus in list(self.lin_buses.values()):
            try:
                bus.close()
            except Exception:
                pass
        self.lin_buses.clear()

        try:
            self._transport.close()
        except Exception:
            pass

    def __enter__(self) -> Bench:
        return self.open()

    def __exit__(self, *_: Any) -> None:
        self.close()

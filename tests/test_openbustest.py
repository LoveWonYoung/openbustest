"""Comprehensive unit tests for OpenBusTest runtime, Restbus, UDS, evidence, reporting, and CLI."""

from __future__ import annotations

from collections import deque
import json
from pathlib import Path
import threading
import time
from typing import Any

import pytest

from openbustest.cli import main as cli_main
from openbustest.runner.evidence import RunRecorder, StepHelper
from openbustest.runtime import (
    Bench,
    BenchConfig,
    BusLoadStats,
    CanFrame,
    EcuSpec,
    LinFrame,
    RxQueueStats,
    UdsRawResponse,
)

SAMPLE_DBC = """\
VERSION ""

NS_ :

BS_:

BU_: VCU BCM

BO_ 256 VCU_PowerCmd: 8 VCU
 SG_ VCU_PowerMode : 0|4@1+ (1,0) [0|15] "" BCM
 SG_ VCU_Speed : 8|16@1+ (0.1,0) [0|6553.5] "kph" BCM

BO_ 512 BCM_Status: 8 BCM
 SG_ BCM_PowerState : 0|4@1+ (1,0) [0|15] "" VCU
 SG_ BCM_Voltage : 8|8@1+ (0.1,0) [0|25.5] "V" VCU

BA_DEF_ BO_ "GenMsgCycleTime" INT 0 65535;
BA_ "GenMsgCycleTime" BO_ 256 50;
VAL_ 256 VCU_PowerMode 0 "OFF" 1 "ACC" 2 "IGN_ON" ;
VAL_ 512 BCM_PowerState 0 "SLEEP" 1 "STANDBY" 2 "RUN" ;
"""

SAMPLE_LDF = """\
LIN_description_file;
LIN_protocol_version = "2.1";
LIN_language_version = "2.1";
LIN_speed = 19.2 kbps;

Nodes {
    Master: BCM, 5 ms, 0.1 ms;
    Slaves: DoorFL;
}

Signals {
    WindowCmd: 8, 0, BCM, DoorFL;
    ActualPos: 8, 0, DoorFL, BCM;
}

Frames {
    DoorCtrl: 0x10, BCM, 1 {
        WindowCmd, 0;
    }
    DoorStat: 0x11, DoorFL, 1 {
        ActualPos, 0;
    }
}

Node_attributes {
    DoorFL {
        LIN_protocol = "2.1";
        configured_NAD = 0x12;
        initial_NAD = 0x12;
        product_id = 0x001E, 0x0001, 0x01;
        P2_min = 50 ms;
        ST_min = 0 ms;
        configurable_frames {
            DoorCtrl;
            DoorStat;
        }
    }
}

Schedule_tables {
    MainTable {
        DoorCtrl delay 10 ms;
        DoorStat delay 10 ms;
    }
}

Signal_encoding_types {
    WindowCmdEnc {
        logical_value, 0, "Stop";
        logical_value, 1, "Up";
        logical_value, 2, "Down";
    }
}

Signal_representation {
    WindowCmdEnc: WindowCmd;
}
"""


class FakePeriodicHandle:
    def __init__(self, frames: list[CanFrame], period_ms: int) -> None:
        self.frames = list(frames)
        self.period_ms = period_ms
        self.cancelled = False
        self.closed = False

    def cancel(self) -> None:
        self.cancelled = True

    def close(self) -> None:
        self.cancelled = True
        self.closed = True


class FakeCanPort:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.rx_queue: deque[CanFrame] = deque()
        self.tx_log: list[CanFrame] = []
        self.periodics: list[FakePeriodicHandle] = []
        self.uds_handler: Any = None
        self.closed = False

    def inject_rx(self, can_id: int, data: bytes, *, is_fd: bool = False) -> None:
        with self._lock:
            self.rx_queue.append(
                CanFrame(
                    can_id=can_id,
                    data=data,
                    direction="rx",
                    is_fd=is_fd,
                    timestamp_us=int(time.monotonic() * 1_000_000),
                )
            )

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
        frame = CanFrame(
            can_id=can_id,
            data=data,
            direction="tx",
            is_fd=is_fd,
            brs=brs,
            is_extended=is_extended,
            is_remote=is_remote,
        )
        with self._lock:
            self.tx_log.append(frame)
            self.rx_queue.append(frame)

    def try_read_events(self, max_events: int = 256) -> list[CanFrame]:
        out: list[CanFrame] = []
        with self._lock:
            while self.rx_queue and len(out) < max_events:
                out.append(self.rx_queue.popleft())
        return out

    def start_periodic(self, frames: list[CanFrame], period_ms: int) -> FakePeriodicHandle:
        h = FakePeriodicHandle(frames, period_ms)
        with self._lock:
            self.periodics.append(h)
            for f in frames:
                self.rx_queue.append(f)
        return h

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
        if self.uds_handler is not None:
            return self.uds_handler(pdu, ecu, functional)
        # Default simulated ECU responses
        if pdu == b"\x10\x03":
            return UdsRawResponse(pdu, b"\x50\x03\x00\x32\x01\xF4", "positive", 4.2)
        if pdu == b"\x27\x01":
            return UdsRawResponse(pdu, b"\x67\x01\x11\x22\x33\x44", "positive", 3.5)
        if pdu == b"\x27\x02\xEE\xDD\xCC\xBB":
            return UdsRawResponse(pdu, b"\x67\x02", "positive", 5.1)
        if pdu == b"\x22\xF1\x90":
            return UdsRawResponse(pdu, b"\x62\xF1\x90" + b"LSVTESTVIN0000001", "positive", 6.0)
        if pdu == b"\x19\x02\xFF":
            # Two DTCs: C10087 (U010087, confirmed 0x09) and 010000 (P010000, pending 0x04)
            return UdsRawResponse(
                pdu,
                b"\x59\x02\xFF\xC1\x00\x87\x09\x01\x00\x00\x04",
                "positive",
                7.3,
            )
        if pdu == b"\x22\xFF\xFF":
            return UdsRawResponse(
                pdu,
                b"\x7F\x22\x31",
                "negative",
                2.5,
                last_nrc=0x31,
                last_nrc_name="requestOutOfRange",
            )
        return UdsRawResponse(pdu, b"", "timeout", 1000.0, timeout_kind="p2", error="P2 timeout")

    def bus_load(self) -> BusLoadStats:
        return BusLoadStats(0.12, 1_000_000_000, 500_000, 2_000_000, len(self.tx_log))

    def rx_stats(self) -> RxQueueStats:
        return RxQueueStats(len(self.tx_log), 0, 0, 8192)

    def close(self) -> None:
        self.closed = True


class FakeLinPort:
    def __init__(self) -> None:
        self.written: list[tuple[int, bytes]] = []
        self.read_map: dict[int, bytes] = {0x11: bytes([75])}
        self.slave_responses: dict[int, bytes] = {}
        self.woke = False
        self.closed = False

    def master_write(self, frame_id: int, data: bytes) -> None:
        self.written.append((frame_id, data))

    def master_read(self, frame_id: int, timeout_ms: int = 100) -> LinFrame:
        return LinFrame(frame_id=frame_id, data=self.read_map.get(frame_id, b"\x00"), direction="rx")

    def try_read(self, max_frames: int = 64) -> list[LinFrame]:
        return []

    def slave_set_response(
        self, frame_id: int, data: bytes, *, classic_checksum: bool = False, single_shot: bool = False
    ) -> None:
        self.slave_responses[frame_id] = data

    def slave_clear_response(self, frame_id: int) -> None:
        self.slave_responses.pop(frame_id, None)

    def wakeup(self) -> None:
        self.woke = True

    def uds_request(
        self, pdu: bytes, *, ecu: EcuSpec, p2_timeout_ms: int | None = None,
        p2_star_timeout_ms: int | None = None, total_timeout_ms: int | None = None,
    ) -> UdsRawResponse:
        return UdsRawResponse(pdu, b"\x62\xF1\x87PART123", "positive", 12.0)

    def close(self) -> None:
        self.closed = True


class FakeTransport:
    def __init__(self) -> None:
        self.can_ports: dict[str, FakeCanPort] = {}
        self.lin_ports: dict[str, FakeLinPort] = {}
        self.closed = False

    def open_can(self, spec: Any) -> FakeCanPort:
        port = FakeCanPort()
        self.can_ports[spec.name] = port
        return port

    def open_lin(self, spec: Any) -> FakeLinPort:
        port = FakeLinPort()
        self.lin_ports[spec.name] = port
        return port

    def start_native_log(self, name: str) -> None:
        pass

    def stop_native_log(self) -> None:
        pass

    def close(self) -> None:
        self.closed = True
        for p in self.can_ports.values():
            p.close()
        for p in self.lin_ports.values():
            p.close()


@pytest.fixture
def sample_bench_files(tmp_path: Path) -> Path:
    (tmp_path / "body.dbc").write_text(SAMPLE_DBC, encoding="utf-8")
    (tmp_path / "door.ldf").write_text(SAMPLE_LDF, encoding="utf-8")
    bench_yaml = tmp_path / "bench.yaml"
    bench_yaml.write_text(
        """\
name: demo_bench
hardware:
  backend: toomoss
  toomoss_model: 504
channels:
  body_can:
    type: can
    channel: 0
    fd: true
    brs: true
    dbc: ./body.dbc
    restbus:
      - message: VCU_PowerCmd
        period_ms: 50
        signals:
          VCU_PowerMode: 0
  door_lin:
    type: lin
    channel: 0
    baudrate: 19200
    ldf: ./door.ldf
ecus:
  bcm:
    channel: body_can
    physical_id: 0x720
    response_id: 0x728
    functional_id: 0x7DF
  door_fl:
    channel: door_lin
    nad: 0x12
""",
        encoding="utf-8",
    )
    return bench_yaml


def test_bench_config_and_restbus_signal_wait(sample_bench_files: Path) -> None:
    cfg = BenchConfig.from_file(sample_bench_files)
    assert cfg.name == "demo_bench"
    assert cfg.can_channels["body_can"].is_fd is True
    assert cfg.ecus["bcm"].physical_id == 0x720
    assert cfg.ecus["door_fl"].protocol == "lin"

    transport = FakeTransport()
    with Bench(cfg, transport=transport) as bench:
        can = bench.can("body_can")
        port = transport.can_ports["body_can"]

        # Initial restbus frame started from bench.yaml
        assert len(port.periodics) == 1
        assert port.periodics[0].period_ms == 50

        # Dynamically update a signal -> restarts periodic cleanly & closes old handle
        can.restbus.set_signal("VCU_PowerMode", "IGN_ON")
        assert len(port.periodics) == 2
        assert port.periodics[0].closed is True
        assert port.periodics[1].frames[0].data[0] == 2

        # Background observer receives BCM_Status (0x200): BCM_PowerState=2 ("RUN"), BCM_Voltage=12.5V (125)
        def _inject() -> None:
            time.sleep(0.03)
            port.inject_rx(0x200, bytes([2, 125, 0, 0, 0, 0, 0, 0]))

        threading.Thread(target=_inject, daemon=True).start()
        sample = can.wait_signal("BCM_PowerState", "RUN", timeout_ms=500)
        assert sample.value == "RUN"
        assert can.get_signal("BCM_Voltage") == pytest.approx(12.5)

        # Timeout error message includes last observed value
        with pytest.raises(TimeoutError, match="BCM_PowerState"):
            can.wait_signal("BCM_PowerState", "SLEEP", timeout_ms=40)

        # LIN write/read via LDF
        lin = bench.lin("door_lin")
        lin.write_frame("DoorCtrl", {"WindowCmd": "Up"})
        assert transport.lin_ports["door_lin"].written == [(0x10, bytes([1]))]
        status = lin.read_signals("DoorStat")
        assert status["signals"]["ActualPos"] == 75

    assert transport.closed is True


def test_uds_fluent_assertions_unlock_dtc_and_keepalive(sample_bench_files: Path) -> None:
    cfg = BenchConfig.from_file(sample_bench_files)
    transport = FakeTransport()
    with Bench(cfg, transport=transport) as bench:
        bcm = bench.uds("bcm")
        bcm.session(0x03).expect_positive()

        # SecurityAccess with custom key_fn (bitwise XOR 0xFF)
        bcm.unlock(level=1, key_fn=lambda seed, lvl: bytes(b ^ 0xFF for b in seed))

        vin = bcm.read_did(0xF190).expect_positive()
        assert vin.ascii == "LSVTESTVIN0000001"

        dtcs = bcm.read_dtc(0x02, 0xFF).expect_positive().parse_dtcs()
        assert len(dtcs) == 2
        assert dtcs[0].code == "U010087" and dtcs[0].confirmed is True
        assert dtcs[1].code == "P010000" and dtcs[1].pending is True

        # Negative response assertion
        bcm.read_did(0xFFFF).expect_nrc(0x31)
        with pytest.raises(AssertionError, match="NRC 0x31"):
            bcm.read_did(0xFFFF).expect_positive()

        # TesterPresent keepalive context manager uses native CanPeriodic on CAN
        port = transport.can_ports["body_can"]
        before = len(port.periodics)
        with bcm.keep_alive(period_ms=500, functional=True):
            assert len(port.periodics) == before + 1
            tp_handle = port.periodics[-1]
            assert tp_handle.frames[0].can_id == 0x7DF
            assert tp_handle.frames[0].data[:3] == b"\x02\x3E\x80"
        assert tp_handle.closed is True

        # LIN UDS
        door = bench.uds("door_fl")
        part = door.read_did(0xF187).expect_positive()
        assert part.ascii == "PART123"


def test_run_recorder_evidence_slice_asc_and_html_report(sample_bench_files: Path, tmp_path: Path) -> None:
    cfg = BenchConfig.from_file(sample_bench_files)
    transport = FakeTransport()
    runs_dir = tmp_path / "runs"
    recorder = RunRecorder(runs_root=runs_dir, bench_name=cfg.name)
    step = StepHelper(recorder)

    with Bench(cfg, transport=transport) as bench:
        recorder.attach_bench(bench)
        can = bench.can("body_can")
        bcm = bench.uds("bcm")

        # Passing case
        recorder.start_case("tests/test_bcm.py::test_pass", "test_pass", "test_bcm.py")
        with step("Read VIN"):
            bcm.read_did(0xF190).expect_positive()
        recorder.finish_case(verdict="pass")

        # Failing case with bus traffic captured in evidence slice
        recorder.start_case("tests/test_bcm.py::test_fail", "test_fail", "test_bcm.py")
        transport.can_ports["body_can"].inject_rx(0x200, bytes([1, 120, 0, 0, 0, 0, 0, 0]))
        can.wait_signal("BCM_PowerState", "STANDBY", timeout_ms=500)
        try:
            with step("Read unsupported DID"):
                bcm.read_did(0xFFFF).expect_positive()
        except AssertionError as exc:
            recorder.finish_case(verdict="fail", error_message=str(exc), error_traceback="tb")

        summary = recorder.finalize()

    assert summary["stats"] == {"total": 2, "passed": 1, "failed": 1, "errors": 0, "skipped": 0}
    run_dir = recorder.run_dir
    assert (run_dir / "summary.json").is_file()
    assert (run_dir / "report.html").is_file()
    assert (run_dir / "traces" / "body_can.asc").is_file()
    assert (runs_dir / "latest.json").is_file()

    # Check HTML report contents
    html = (run_dir / "report.html").read_text(encoding="utf-8")
    assert "test_pass" in html and "test_fail" in html
    assert "Read unsupported DID" in html

    # Check failure evidence JSON contains decoded bus slice
    ev_rel = summary["cases"][1]["evidence"]
    ev_data = json.loads((run_dir / ev_rel).read_text(encoding="utf-8"))
    assert ev_data["verdict"] == "fail"
    assert "body_can" in ev_data["bus_slice"]
    assert any(f.get("message") == "BCM_Status" for f in ev_data["bus_slice"]["body_can"])

    # CLI evidence command works against generated run
    rc = cli_main(["evidence", "--runs-dir", str(runs_dir), "--json"])
    assert rc == 0


def test_cli_info_and_db_commands(sample_bench_files: Path, capsys: pytest.CaptureFixture[str]) -> None:
    rc = cli_main(["info", "--bench", str(sample_bench_files), "--json"])
    assert rc == 0
    info = json.loads(capsys.readouterr().out)
    assert info["bench"]["name"] == "demo_bench"
    assert "body_can" in info["bench"]["can_channels"]

    rc = cli_main(["db", "search", "Power", "--bench", str(sample_bench_files), "--json"])
    assert rc == 0
    search = json.loads(capsys.readouterr().out)
    assert any(m["name"] == "VCU_PowerCmd" for block in search for m in block.get("messages", []))

    rc = cli_main(["db", "msg", "VCU_PowerCmd", "--bench", str(sample_bench_files), "--json"])
    assert rc == 0
    detail = json.loads(capsys.readouterr().out)
    assert detail["message"]["can_id"] == 0x100

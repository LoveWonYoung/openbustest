"""Structured test execution timeline, failure bus-frame slicing, and automated HTML reporting."""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime
import json
from pathlib import Path
import re
import threading
import time
from typing import Any, Iterator

from openbustest.runtime.session import Bench

from .report import HardwareInterface, TestReport, Verdict


def _safe_filename(name: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_.-]+", "_", name).strip("_")
    return cleaned[:120] or "case"


@dataclass
class RecordedEvent:
    rel_s: float
    kind: str
    summary: str
    details: dict[str, Any] = field(default_factory=dict)
    step_name: str | None = None


@dataclass
class RecordedStep:
    name: str
    start_rel_s: float
    end_rel_s: float = 0.0
    status: str = "pass"  # pass | fail
    error: str | None = None
    events: list[RecordedEvent] = field(default_factory=list)


@dataclass
class CaseRecord:
    nodeid: str
    name: str
    group: str
    verdict: str = "not_executed"  # pass | fail | error | skipped
    begin_time: datetime = field(default_factory=datetime.now)
    end_time: datetime = field(default_factory=datetime.now)
    start_rel_s: float = 0.0
    end_rel_s: float = 0.0
    duration_ms: float = 0.0
    error_message: str | None = None
    error_traceback: str | None = None
    steps: list[RecordedStep] = field(default_factory=list)
    events: list[RecordedEvent] = field(default_factory=list)
    evidence_file: str | None = None


class StepHelper:
    """Fixture object allowing `with step('title'):` blocks inside pytest tests."""

    def __init__(self, recorder: RunRecorder) -> None:
        self._recorder = recorder

    @contextmanager
    def __call__(self, title: str) -> Iterator[RecordedStep]:
        step_obj = self._recorder.begin_step(title)
        try:
            yield step_obj
        except BaseException as exc:
            self._recorder.end_step(step_obj, status="fail", error=f"{type(exc).__name__}: {exc}")
            raise
        else:
            self._recorder.end_step(step_obj, status="pass")

    def info(self, message: str, **details: Any) -> None:
        self._recorder.record_event("step.info", message, details)


class RunRecorder:
    """Collects per-case timelines, captures failure evidence slices, and emits run artifacts."""

    def __init__(
        self,
        *,
        runs_root: str | Path = "runs",
        bench_name: str = "default",
        title: str | None = None,
        evidence_window_s: float = 3.0,
    ) -> None:
        self.begin_time = datetime.now()
        self.start_mono = time.monotonic()
        self.bench_name = bench_name
        self.title = title or f"OpenBusTest - {bench_name}"
        self.evidence_window_s = evidence_window_s

        self.run_id = f"{self.begin_time.strftime('%Y%m%d_%H%M%S')}_{_safe_filename(bench_name)}"
        self.runs_root = Path(runs_root).expanduser().resolve()
        self.run_dir = self.runs_root / self.run_id
        self.evidence_dir = self.run_dir / "evidence"
        self.traces_dir = self.run_dir / "traces"

        self._lock = threading.RLock()
        self.cases: list[CaseRecord] = []
        self._current_case: CaseRecord | None = None
        self._active_step: RecordedStep | None = None
        self._bench: Bench | None = None

    def attach_bench(self, bench: Bench) -> None:
        self._bench = bench
        bench.set_event_hook(self.record_event)

    def _rel_s(self) -> float:
        return round(time.monotonic() - self.start_mono, 6)

    def start_case(self, nodeid: str, name: str, group: str) -> CaseRecord:
        with self._lock:
            rec = CaseRecord(
                nodeid=nodeid,
                name=name,
                group=group,
                begin_time=datetime.now(),
                start_rel_s=self._rel_s(),
            )
            self._current_case = rec
            self._active_step = None
            return rec

    def begin_step(self, title: str) -> RecordedStep:
        with self._lock:
            step_obj = RecordedStep(name=title, start_rel_s=self._rel_s())
            if self._current_case is not None:
                self._current_case.steps.append(step_obj)
            self._active_step = step_obj
            return step_obj

    def end_step(self, step_obj: RecordedStep, *, status: str = "pass", error: str | None = None) -> None:
        with self._lock:
            step_obj.end_rel_s = self._rel_s()
            step_obj.status = status
            step_obj.error = error
            if self._active_step is step_obj:
                self._active_step = None

    def record_event(self, kind: str, summary: str, details: dict[str, Any] | None = None) -> None:
        with self._lock:
            if self._current_case is None:
                return
            ev = RecordedEvent(
                rel_s=self._rel_s(),
                kind=kind,
                summary=summary,
                details=dict(details or {}),
                step_name=self._active_step.name if self._active_step is not None else None,
            )
            self._current_case.events.append(ev)
            if self._active_step is not None:
                self._active_step.events.append(ev)

    def finish_case(
        self,
        *,
        verdict: str,
        error_message: str | None = None,
        error_traceback: str | None = None,
    ) -> CaseRecord | None:
        with self._lock:
            rec = self._current_case
            if rec is None:
                return None
            rec.verdict = verdict
            rec.end_time = datetime.now()
            rec.end_rel_s = self._rel_s()
            rec.duration_ms = round((rec.end_rel_s - rec.start_rel_s) * 1000.0, 2)
            rec.error_message = error_message
            rec.error_traceback = error_traceback
            self._current_case = None
            self._active_step = None
            self.cases.append(rec)

        if verdict in ("fail", "error"):
            self._write_failure_evidence(rec)
        return rec

    def _write_failure_evidence(self, rec: CaseRecord) -> None:
        self.evidence_dir.mkdir(parents=True, exist_ok=True)
        fname = f"{_safe_filename(rec.nodeid)}.json"
        out_path = self.evidence_dir / fname
        bus_slice: dict[str, list[dict[str, Any]]] = {}
        if self._bench is not None:
            try:
                bus_slice = self._bench.snapshot_all_frames(
                    window_s=self.evidence_window_s,
                    max_frames_per_channel=120,
                )
            except Exception:
                bus_slice = {}

        payload = {
            "run_id": self.run_id,
            "nodeid": rec.nodeid,
            "case": rec.name,
            "verdict": rec.verdict,
            "duration_ms": rec.duration_ms,
            "error": rec.error_message,
            "steps": [
                {
                    "name": s.name,
                    "status": s.status,
                    "duration_ms": round((s.end_rel_s - s.start_rel_s) * 1000.0, 2),
                    "error": s.error,
                    "events": [
                        {"rel_s": e.rel_s, "kind": e.kind, "summary": e.summary, "details": e.details}
                        for e in s.events
                    ],
                }
                for s in rec.steps
            ],
            "unscoped_events": [
                {"rel_s": e.rel_s, "kind": e.kind, "summary": e.summary, "details": e.details}
                for e in rec.events
                if e.step_name is None
            ],
            "bus_slice": bus_slice,
            "traceback": rec.error_traceback,
        }
        out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        rec.evidence_file = f"evidence/{fname}"

    def finalize(self) -> dict[str, Any]:
        """Write traces, summary.json, latest.json, and CANoe-style report.html."""
        self.run_dir.mkdir(parents=True, exist_ok=True)
        end_time = datetime.now()
        end_rel_s = self._rel_s()

        trace_files: list[str] = []
        if self._bench is not None:
            try:
                written = self._bench.export_traces(self.traces_dir)
                trace_files = [str(p.relative_to(self.run_dir)) for p in written]
            except Exception:
                trace_files = []

        # Build CANoe-style HTML report
        report = TestReport(
            title=self.title,
            begin_time=self.begin_time,
            end_time=end_time,
            begin_timestamp=0.0,
            end_timestamp=end_rel_s,
        )

        if self._bench is not None:
            can_ifaces = [
                HardwareInterface(
                    channel=f"CAN {spec.channel} ({name})",
                    device=f"{spec.backend or self._bench.config.hardware.backend} "
                    f"{'CAN-FD' if spec.is_fd else 'CAN'} {spec.nominal_bitrate // 1000}kbps",
                )
                for name, spec in self._bench.config.can_channels.items()
            ]
            if can_ifaces:
                report.add_hardware_section("CAN Interfaces", can_ifaces)
            lin_ifaces = [
                HardwareInterface(
                    channel=f"LIN {spec.channel} ({name})",
                    device=f"{spec.backend or self._bench.config.hardware.backend} "
                    f"LIN {spec.baudrate}bps ({'Master' if spec.master else 'Slave'})",
                )
                for name, spec in self._bench.config.lin_channels.items()
            ]
            if lin_ifaces:
                report.add_hardware_section("LIN Interfaces", lin_ifaces)

        for tf in trace_files:
            report.add_log_recording(0.0, end_rel_s, tf)

        groups_map: dict[str, Any] = {}
        verdict_map = {
            "pass": Verdict.PASS,
            "fail": Verdict.FAIL,
            "error": Verdict.ERROR,
            "skipped": Verdict.NOT_EXECUTED,
        }
        for rec in self.cases:
            grp = groups_map.get(rec.group)
            if grp is None:
                grp = report.add_group(rec.group)
                groups_map[rec.group] = grp
            tc = grp.add_case(
                rec.name,
                description=rec.nodeid,
                verdict=verdict_map.get(rec.verdict, Verdict.NONE),
                begin_time=rec.begin_time,
                end_time=rec.end_time,
                begin_timestamp=rec.start_rel_s,
                end_timestamp=rec.end_rel_s,
            )
            if rec.steps:
                for st in rec.steps:
                    tc.info(f"Step: {st.name}", timestamp=st.start_rel_s)
                    for ev in st.events:
                        tc.add_step(ev.summary, step_type=ev.kind, result="-", timestamp=ev.rel_s)
                    if st.status == "fail":
                        tc.fail_step(st.error or f"Step failed: {st.name}", timestamp=st.end_rel_s)
                    else:
                        tc.pass_step(f"Step passed: {st.name}", timestamp=st.end_rel_s)
                for ev in rec.events:
                    if ev.step_name is None:
                        tc.add_step(ev.summary, step_type=ev.kind, result="-", timestamp=ev.rel_s)
            else:
                for ev in rec.events:
                    tc.add_step(ev.summary, step_type=ev.kind, result="-", timestamp=ev.rel_s)
            if rec.verdict in ("fail", "error") and rec.error_message:
                tc.fail_step(rec.error_message, timestamp=rec.end_rel_s)
            elif rec.verdict == "pass" and not tc.steps:
                tc.pass_step("Passed", timestamp=rec.end_rel_s)

        report_path = self.run_dir / "report.html"
        report.save(report_path)

        stats = {
            "total": len(self.cases),
            "passed": sum(1 for c in self.cases if c.verdict == "pass"),
            "failed": sum(1 for c in self.cases if c.verdict == "fail"),
            "errors": sum(1 for c in self.cases if c.verdict == "error"),
            "skipped": sum(1 for c in self.cases if c.verdict == "skipped"),
        }
        summary = {
            "run_id": self.run_id,
            "bench": self.bench_name,
            "begin_time": self.begin_time.isoformat(timespec="seconds"),
            "end_time": end_time.isoformat(timespec="seconds"),
            "duration_s": round(end_rel_s, 3),
            "stats": stats,
            "report_html": str(report_path),
            "traces": trace_files,
            "cases": [
                {
                    "nodeid": c.nodeid,
                    "name": c.name,
                    "verdict": c.verdict,
                    "duration_ms": c.duration_ms,
                    "error": c.error_message,
                    "evidence": c.evidence_file,
                }
                for c in self.cases
            ],
        }
        summary_path = self.run_dir / "summary.json"
        summary_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")

        latest_path = self.runs_root / "latest.json"
        latest_path.write_text(
            json.dumps(
                {
                    "run_id": self.run_id,
                    "run_dir": str(self.run_dir),
                    "summary": str(summary_path),
                    "report_html": str(report_path),
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        return summary

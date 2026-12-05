"""Pytest plugin providing bench/can/lin/uds/step fixtures and automatic evidence/report capture."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Iterator

import pytest

from openbustest.runtime.bench import BenchConfig
from openbustest.runtime.can_bus import CanBus
from openbustest.runtime.lin_bus import LinBus
from openbustest.runtime.session import Bench
from openbustest.runtime.uds import UdsClient

from .evidence import RunRecorder, StepHelper

_RECORDER_KEY = pytest.StashKey[RunRecorder | None]()
_BENCH_CFG_KEY = pytest.StashKey[BenchConfig | None]()


def pytest_addoption(parser: pytest.Parser) -> None:
    group = parser.getgroup("openbustest", "OpenBusTest automotive bus testing")
    group.addoption(
        "--bench",
        action="store",
        default=None,
        help="Path to bench.yaml configuration file (or set OPENBUSTEST_BENCH).",
    )
    group.addoption(
        "--obt-runs-dir",
        action="store",
        default="runs",
        help="Directory where OpenBusTest writes run summaries, failure evidence, traces, and HTML reports.",
    )
    group.addoption(
        "--obt-no-report",
        action="store_true",
        default=False,
        help="Disable automatic run directory / evidence / HTML report generation.",
    )


def _resolve_bench_path(config: pytest.Config) -> Path | None:
    cli_val = config.getoption("--bench", default=None)
    env_val = os.environ.get("OPENBUSTEST_BENCH", "").strip()
    raw = cli_val or env_val
    if not raw:
        return None
    return Path(raw).expanduser().resolve()


def pytest_configure(config: pytest.Config) -> None:
    bench_path = _resolve_bench_path(config)
    if bench_path is None:
        config.stash[_BENCH_CFG_KEY] = None
        config.stash[_RECORDER_KEY] = None
        return

    bench_cfg = BenchConfig.from_file(bench_path)
    config.stash[_BENCH_CFG_KEY] = bench_cfg
    if config.getoption("--obt-no-report", default=False):
        config.stash[_RECORDER_KEY] = None
        return

    runs_dir = config.getoption("--obt-runs-dir", default="runs")
    config.stash[_RECORDER_KEY] = RunRecorder(
        runs_root=runs_dir,
        bench_name=bench_cfg.name,
    )


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item: pytest.Item, call: pytest.CallInfo[Any]) -> Iterator[None]:
    outcome = yield
    rep = outcome.get_result()
    recorder = item.config.stash.get(_RECORDER_KEY, None)
    if recorder is None:
        return

    if rep.when == "setup":
        group_name = item.parent.name if item.parent is not None else "Tests"
        recorder.start_case(item.nodeid, item.name, group_name)
        if rep.failed:
            recorder.finish_case(
                verdict="error",
                error_message=_extract_short_error(rep),
                error_traceback=str(rep.longrepr),
            )
        elif rep.skipped:
            recorder.finish_case(verdict="skipped")
    elif rep.when == "call":
        if rep.passed:
            recorder.finish_case(verdict="pass")
        elif rep.failed:
            recorder.finish_case(
                verdict="fail",
                error_message=_extract_short_error(rep),
                error_traceback=str(rep.longrepr),
            )
        elif rep.skipped:
            recorder.finish_case(verdict="skipped")
    elif rep.when == "teardown" and rep.failed:
        # Only record teardown error if call had not already failed.
        if recorder.cases and recorder.cases[-1].nodeid == item.nodeid and recorder.cases[-1].verdict == "pass":
            recorder.cases[-1].verdict = "error"
            recorder.cases[-1].error_message = _extract_short_error(rep)
            recorder.cases[-1].error_traceback = str(rep.longrepr)


def _extract_short_error(rep: pytest.TestReport) -> str:
    longrepr = rep.longrepr
    reprcrash = getattr(longrepr, "reprcrash", None)
    if reprcrash is not None and getattr(reprcrash, "message", None):
        return str(reprcrash.message)
    text = str(longrepr or "").strip()
    if not text:
        return "Test failed"
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    return lines[-1] if lines else text[:200]


def pytest_sessionfinish(session: pytest.Session, exitstatus: int) -> None:
    recorder = session.config.stash.get(_RECORDER_KEY, None)
    if recorder is None or not recorder.cases:
        return
    summary = recorder.finalize()
    tr = session.config.pluginmanager.get_plugin("terminalreporter")
    if tr is not None:
        tr.write_sep("-", "OpenBusTest Run Artifacts")
        tr.write_line(f"Run ID : {summary['run_id']}")
        tr.write_line(f"Summary: {recorder.run_dir / 'summary.json'}")
        tr.write_line(f"Report : {summary['report_html']}")
        failed = [c for c in summary["cases"] if c["verdict"] in ("fail", "error")]
        if failed:
            tr.write_line(f"Evidence ({len(failed)} failed):")
            for c in failed:
                if c.get("evidence"):
                    tr.write_line(f"  - {c['nodeid']} -> {recorder.run_dir / c['evidence']}")


@pytest.fixture(scope="session")
def bench_config(request: pytest.FixtureRequest) -> BenchConfig:
    cfg = request.config.stash.get(_BENCH_CFG_KEY, None)
    if cfg is None:
        pytest.fail(
            "OpenBusTest bench config not loaded. Pass --bench path/to/bench.yaml "
            "or set OPENBUSTEST_BENCH."
        )
    return cfg


@pytest.fixture(scope="session")
def bench(request: pytest.FixtureRequest, bench_config: BenchConfig) -> Iterator[Bench]:
    live_bench = Bench(bench_config)
    recorder = request.config.stash.get(_RECORDER_KEY, None)
    if recorder is not None:
        recorder.attach_bench(live_bench)
    try:
        yield live_bench
    finally:
        live_bench.close()


@pytest.fixture
def can(bench: Bench) -> CanBus:
    return bench.can()


@pytest.fixture
def lin(bench: Bench) -> LinBus:
    return bench.lin()


@pytest.fixture
def uds(bench: Bench) -> UdsClient:
    return bench.uds()


@pytest.fixture
def step(request: pytest.FixtureRequest) -> StepHelper:
    recorder = request.config.stash.get(_RECORDER_KEY, None)
    if recorder is None:
        # Lightweight no-op recorder when --obt-no-report is used.
        recorder = RunRecorder(bench_name="ephemeral")
    return StepHelper(recorder)

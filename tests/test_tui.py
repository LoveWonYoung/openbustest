"""Headless tests for OpenBusTest single-input slash-command TUI."""

from __future__ import annotations

import asyncio
from pathlib import Path

from textual.widgets import Input, OptionList

from openbustest.runner.evidence import RunRecorder, StepHelper
from openbustest.runtime import Bench, BenchConfig
from openbustest.tui import COMMANDS, OpenBusTestTUI
from test_openbustest import FakeTransport, SAMPLE_DBC, SAMPLE_LDF


def _prepare_sample_run(tmp_path: Path) -> tuple[Path, Path]:
    (tmp_path / "body.dbc").write_text(SAMPLE_DBC, encoding="utf-8")
    (tmp_path / "door.ldf").write_text(SAMPLE_LDF, encoding="utf-8")
    bench_yaml = tmp_path / "bench.yaml"
    bench_yaml.write_text(
        """\
name: tui_bench
hardware:
  backend: toomoss
channels:
  body_can:
    type: can
    channel: 0
    fd: true
    dbc: ./body.dbc
ecus:
  bcm:
    channel: body_can
    physical_id: 0x720
    response_id: 0x728
""",
        encoding="utf-8",
    )

    runs_dir = tmp_path / "runs"
    cfg = BenchConfig.from_file(bench_yaml)
    transport = FakeTransport()
    recorder = RunRecorder(runs_root=runs_dir, bench_name=cfg.name)
    step = StepHelper(recorder)

    with Bench(cfg, transport=transport) as bench:
        recorder.attach_bench(bench)
        can = bench.can("body_can")
        bcm = bench.uds("bcm")

        recorder.start_case("tests/test_bcm.py::test_ok", "test_ok", "test_bcm.py")
        with step("Read VIN"):
            bcm.read_did(0xF190).expect_positive()
        recorder.finish_case(verdict="pass")

        recorder.start_case("tests/test_bcm.py::test_fail", "test_fail", "test_bcm.py")
        transport.can_ports["body_can"].inject_rx(0x200, bytes([2, 125, 0, 0, 0, 0, 0, 0]))
        can.wait_signal("BCM_PowerState", "RUN", timeout_ms=500)
        try:
            with step("Read invalid DID"):
                bcm.read_did(0xFFFF).expect_positive()
        except AssertionError as exc:
            recorder.finish_case(verdict="fail", error_message=str(exc))

        recorder.finalize()

    return runs_dir, bench_yaml


def test_slash_menu_popup_filter_and_tab_complete(tmp_path: Path) -> None:
    async def _run() -> None:
        app = OpenBusTestTUI(runs_dir=tmp_path / "empty_runs")
        async with app.run_test(size=(120, 36)) as pilot:
            await pilot.pause()
            menu = app.query_one("#slash-menu", OptionList)
            inp = app.query_one("#cmd-input", Input)
            assert not menu.has_class("visible")

            # Typing '/' opens full command popup
            await pilot.press("/")
            await pilot.pause()
            assert menu.has_class("visible")
            assert menu.option_count == len(COMMANDS)

            # Typing 'ev' filters down to /evidence
            await pilot.press("e", "v")
            await pilot.pause()
            assert menu.option_count == 1

            # Tab completes /evidence into input and closes popup
            await pilot.press("tab")
            await pilot.pause()
            assert inp.value == "/evidence"
            assert not menu.has_class("visible")

            # Esc dismisses menu cleanly
            inp.value = "/"
            await pilot.pause()
            assert menu.has_class("visible")
            await pilot.press("escape")
            await pilot.pause()
            assert not menu.has_class("visible")

    asyncio.run(_run())


def test_slash_commands_runs_evidence_db_and_clear(tmp_path: Path) -> None:
    runs_dir, bench_yaml = _prepare_sample_run(tmp_path)

    async def _run() -> None:
        app = OpenBusTestTUI(runs_dir=runs_dir, bench_path=bench_yaml)
        async with app.run_test(size=(120, 36)) as pilot:
            await pilot.pause()
            inp = app.query_one("#cmd-input", Input)

            for cmd in ("/info", "/runs", "/evidence", "/evidence test_fail", "/db Power", "/msg VCU_PowerCmd", "/clear"):
                inp.value = cmd
                await pilot.press("enter")
                await pilot.pause()
                assert inp.value == ""

            # Up arrow recalls last command from history
            await pilot.press("up")
            await pilot.pause()
            assert inp.value == "/clear"

    asyncio.run(_run())


def test_slash_new_creates_project_and_activates_bench(tmp_path: Path) -> None:
    target = tmp_path / "new_ecu_proj"

    async def _run() -> None:
        app = OpenBusTestTUI(runs_dir=tmp_path / "initial_runs")
        async with app.run_test(size=(120, 36)) as pilot:
            await pilot.pause()
            inp = app.query_one("#cmd-input", Input)
            inp.value = f"/new {target} --backend toomoss --ecu bcm --req-id 0x720 --resp-id 0x728"
            await pilot.press("enter")
            await pilot.pause()

            assert (target / "bench.yaml").is_file()
            assert (target / "test_smoke.py").is_file()
            assert (target / "AGENTS.md").is_file()
            assert app.bench_path == (target / "bench.yaml").resolve()
            assert app.runs_dir == (target / "runs").resolve()

            # Follow-up /info should immediately read the newly created bench
            inp.value = "/info"
            await pilot.press("enter")
            await pilot.pause()
            assert inp.value == ""

    asyncio.run(_run())

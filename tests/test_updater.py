"""Offline unit tests for OpenBusTest self-updater, CLI `obt update`, and TUI `/update`."""

from __future__ import annotations

import asyncio
import io
import json
from pathlib import Path
import subprocess

import pytest
from textual.widgets import Input

from openbustest import updater
from openbustest.cli import main as cli_main
from openbustest.tui import OpenBusTestTUI


class _FakeHttpResponse:
    def __init__(self, payload: dict) -> None:
        self._buf = io.BytesIO(json.dumps(payload).encode("utf-8"))

    def read(self) -> bytes:
        return self._buf.read()

    def __enter__(self) -> _FakeHttpResponse:
        return self

    def __exit__(self, *args: object) -> None:
        return None


def test_version_parsing_and_comparison() -> None:
    assert updater.is_newer_version("0.1.1", "0.1.0") is True
    assert updater.is_newer_version("v0.2.0", "0.1.9") is True
    assert updater.is_newer_version("0.1.0", "0.1.0") is False
    assert updater.is_newer_version("0.1.0", "0.1.1") is False
    assert updater.is_newer_version("0.1.0", "0.1.0rc1") is True
    assert updater.is_newer_version("0.1.0rc2", "0.1.0rc1") is True
    assert updater.is_newer_version("0.1.0a1", "0.1.0") is False


def test_check_for_update_parses_remote_version_json(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(updater, "current_version", lambda: "0.1.0")
    monkeypatch.setattr(
        updater,
        "urlopen",
        lambda req, timeout=10.0: _FakeHttpResponse(
            {
                "latest_version": "0.2.0",
                "tag": "v0.2.0",
                "index_url": "https://example.test/simple/",
                "release_url": "https://github.com/LoveWonYoung/openbustest/releases/tag/v0.2.0",
                "published_at": "2026-12-05T14:00:00Z",
            }
        ),
    )

    info = updater.check_for_update()
    assert info.current_version == "0.1.0"
    assert info.latest_version == "0.2.0"
    assert info.update_available is True
    assert info.index_url == "https://example.test/simple/"


def test_perform_update_posix_and_windows_detached(monkeypatch: pytest.MonkeyPatch) -> None:
    # POSIX synchronous execution
    captured_run: list[list[str]] = []

    def _fake_run(cmd: list[str], capture_output: bool = True, text: bool = True) -> subprocess.CompletedProcess[str]:
        captured_run.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, stdout="Installed 1 package\n", stderr="")

    monkeypatch.setattr(updater.sys, "platform", "darwin")
    monkeypatch.setattr(updater.subprocess, "run", _fake_run)
    res = updater.perform_update(index_url="https://example.test/simple/", uv_exe="/usr/bin/uv")
    assert res.updated is True
    assert res.detached is False
    assert captured_run[0] == [
        "/usr/bin/uv",
        "tool",
        "install",
        "--force",
        "--upgrade-package",
        "openbustest",
        "--extra-index-url",
        "https://example.test/simple/",
        "openbustest",
    ]

    # Windows detached console updater
    captured_popen: list[tuple[list[str], int]] = []

    class _FakePopen:
        def __init__(self, args: list[str], creationflags: int = 0) -> None:
            captured_popen.append((args, creationflags))

    monkeypatch.setattr(updater.sys, "platform", "win32")
    monkeypatch.setattr(updater.subprocess, "Popen", _FakePopen)
    win_res = updater.perform_update(index_url="https://example.test/simple/", uv_exe="C:\\uv\\uv.exe")
    assert win_res.updated is True
    assert win_res.detached is True
    assert len(captured_popen) == 1
    popen_args, _ = captured_popen[0]
    assert popen_args[0] == "cmd.exe"
    assert popen_args[1] == "/c"
    assert "uv.exe" in popen_args[2]
    assert "--extra-index-url https://example.test/simple/" in popen_args[2]


def test_cli_update_check_and_install(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    import openbustest.cli as cli_mod

    monkeypatch.setattr(
        cli_mod,
        "check_for_update",
        lambda **_kw: updater.UpdateInfo(
            current_version="0.1.0",
            latest_version="0.1.2",
            update_available=True,
            index_url="https://example.test/simple/",
        ),
    )

    rc = cli_main(["update", "--check", "--json"])
    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["update_available"] is True
    assert payload["latest_version"] == "0.1.2"

    called: list[str] = []

    def _fake_perform(*, index_url: str | None = None, **_kw: object) -> updater.UpdateResult:
        called.append(str(index_url))
        return updater.UpdateResult(
            updated=True,
            detached=False,
            command=["uv", "tool", "install"],
            returncode=0,
            message="Updated successfully.",
        )

    monkeypatch.setattr(cli_mod, "perform_update", _fake_perform)
    rc2 = cli_main(["update"])
    assert rc2 == 0
    assert called == ["https://example.test/simple/"]


def test_tui_slash_update_check_and_run(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import openbustest.tui as tui_mod

    monkeypatch.setattr(
        tui_mod,
        "check_for_update",
        lambda **_kw: updater.UpdateInfo(
            current_version="0.1.0",
            latest_version="0.1.3",
            update_available=True,
            index_url="https://example.test/simple/",
        ),
    )

    called: list[str] = []
    monkeypatch.setattr(
        tui_mod,
        "perform_update",
        lambda *, index_url=None, **_kw: (
            called.append(str(index_url)),
            updater.UpdateResult(
                updated=True,
                detached=False,
                command=["uv"],
                returncode=0,
                message="Updated successfully.",
            ),
        )[1],
    )

    async def _run() -> None:
        app = OpenBusTestTUI(runs_dir=tmp_path / "runs")
        async with app.run_test(size=(120, 36)) as pilot:
            await pilot.pause()
            inp = app.query_one("#cmd-input", Input)
            inp.value = "/update --check"
            await pilot.press("enter")
            await pilot.pause()
            assert called == []

            inp.value = "/update"
            await pilot.press("enter")
            await pilot.pause()
            assert called == ["https://example.test/simple/"]

    asyncio.run(_run())

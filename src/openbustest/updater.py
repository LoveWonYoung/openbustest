"""Self-update helpers powered by GitHub Releases + GitHub Pages PEP 503 index."""

from __future__ import annotations

from dataclasses import dataclass
from importlib.metadata import PackageNotFoundError, version as pkg_version
import json
import os
import re
import shutil
import subprocess
import sys
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

PACKAGE_NAME = "openbustest"
DEFAULT_PAGES_BASE = "https://lovewonyoung.github.io/openbustest"
DEFAULT_INDEX_URL = f"{DEFAULT_PAGES_BASE}/simple/"
DEFAULT_VERSION_URL = f"{DEFAULT_PAGES_BASE}/version.json"

_PRE_STAGE_ORDER = {"dev": 0, "a": 1, "alpha": 1, "b": 2, "beta": 2, "rc": 3}
_VER_RE = re.compile(
    r"^[vV]?(?P<release>\d+(?:\.\d+)*)"
    r"(?:[\.\-]?(?P<pre_type>dev|alpha|beta|rc|a|b)(?P<pre_num>\d*))?",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class UpdateInfo:
    current_version: str
    latest_version: str
    update_available: bool
    index_url: str
    release_url: str = ""
    published_at: str = ""


@dataclass(frozen=True)
class UpdateResult:
    updated: bool
    detached: bool
    command: list[str]
    returncode: int = 0
    stdout: str = ""
    stderr: str = ""
    message: str = ""


def current_version() -> str:
    try:
        return pkg_version(PACKAGE_NAME)
    except PackageNotFoundError:
        from openbustest import __version__

        return __version__


def resolve_index_url(explicit: str | None = None) -> str:
    if explicit and explicit.strip():
        return explicit.strip()
    env = os.environ.get("OPENBUSTEST_INDEX_URL", "").strip()
    return env or DEFAULT_INDEX_URL


def resolve_version_url(explicit: str | None = None) -> str:
    if explicit and explicit.strip():
        return explicit.strip()
    env = os.environ.get("OPENBUSTEST_VERSION_URL", "").strip()
    return env or DEFAULT_VERSION_URL


def parse_version(raw: str) -> tuple[tuple[int, ...], int, int, int]:
    """Parse PEP 440-like version into a comparable tuple: (release, is_final, pre_stage, pre_num)."""
    text = str(raw).strip()
    m = _VER_RE.match(text)
    if not m:
        return ((0,), 0, 0, 0)
    release_parts = [int(x) for x in m.group("release").split(".")]
    while len(release_parts) < 3:
        release_parts.append(0)
    pre_type = m.group("pre_type")
    if pre_type:
        stage = _PRE_STAGE_ORDER.get(pre_type.lower(), 0)
        pre_num = int(m.group("pre_num") or 0)
        return (tuple(release_parts), 0, stage, pre_num)
    return (tuple(release_parts), 1, 99, 0)


def is_newer_version(latest: str, current: str) -> bool:
    return parse_version(latest) > parse_version(current)


def check_for_update(
    *,
    version_url: str | None = None,
    index_url: str | None = None,
    timeout: float = 10.0,
) -> UpdateInfo:
    """Fetch remote version.json and compare against installed openbustest version."""
    v_url = resolve_version_url(version_url)
    cur = current_version()
    req = Request(
        v_url,
        headers={
            "User-Agent": f"{PACKAGE_NAME}/{cur}",
            "Accept": "application/json",
            "Cache-Control": "no-cache",
        },
    )
    try:
        with urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8")
    except HTTPError as exc:
        raise RuntimeError(f"Failed to check updates from {v_url}: HTTP {exc.code}") from exc
    except URLError as exc:
        raise RuntimeError(f"Network error checking updates from {v_url}: {exc.reason}") from exc

    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"Invalid JSON returned from {v_url}: {exc}") from exc

    latest = str(data.get("latest_version") or "").strip()
    if not latest or latest == "0.0.0":
        raise RuntimeError(f"No published release found yet at {v_url}")

    resolved_idx = resolve_index_url(index_url or data.get("index_url"))
    return UpdateInfo(
        current_version=cur,
        latest_version=latest,
        update_available=is_newer_version(latest, cur),
        index_url=resolved_idx,
        release_url=str(data.get("release_url") or ""),
        published_at=str(data.get("published_at") or ""),
    )


def build_update_command(index_url: str, *, uv_exe: str | None = None) -> list[str]:
    exe = uv_exe or shutil.which("uv")
    if not exe:
        raise RuntimeError(
            "Cannot find `uv` in PATH. Install uv or run manually:\n"
            f"  uv tool install --force --upgrade-package {PACKAGE_NAME} --extra-index-url {index_url} {PACKAGE_NAME}"
        )
    return [
        exe,
        "tool",
        "install",
        "--force",
        "--upgrade-package",
        PACKAGE_NAME,
        "--extra-index-url",
        index_url,
        PACKAGE_NAME,
    ]


def perform_update(
    *,
    index_url: str | None = None,
    detach_on_windows: bool = True,
    uv_exe: str | None = None,
) -> UpdateResult:
    """Install the latest openbustest wheel via `uv tool install`.

    On Windows, spawns a detached console updater so the running `obt.exe` shim
    can exit first and release its Windows file lock before replacement.
    """
    resolved_idx = resolve_index_url(index_url)
    cmd = build_update_command(resolved_idx, uv_exe=uv_exe)

    if sys.platform == "win32" and detach_on_windows:
        cmd_str = subprocess.list2cmdline(cmd)
        # Wait ~1s for the parent obt.exe process to exit, then run uv tool install;
        # pause only if installation fails so the user can inspect the error.
        shell_line = f"ping 127.0.0.1 -n 2 >nul & {cmd_str} || pause"
        flags = getattr(subprocess, "CREATE_NEW_CONSOLE", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        subprocess.Popen(["cmd.exe", "/c", shell_line], creationflags=flags)
        return UpdateResult(
            updated=True,
            detached=True,
            command=cmd,
            returncode=0,
            message=(
                "Launched detached Windows updater window. "
                "Current process will exit so obt.exe can be replaced safely."
            ),
        )

    proc = subprocess.run(cmd, capture_output=True, text=True)
    ok = proc.returncode == 0
    return UpdateResult(
        updated=ok,
        detached=False,
        command=cmd,
        returncode=proc.returncode,
        stdout=proc.stdout,
        stderr=proc.stderr,
        message="Updated successfully." if ok else f"Update failed (exit code {proc.returncode}).",
    )

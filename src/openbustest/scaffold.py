"""Project scaffolding for new ECU test directories (`obt new` / TUI `/new`)."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from openbustest.runtime.bench import parse_int

VALID_BACKENDS = ("auto", "toomoss", "vector", "pcan", "tsmaster", "mock")
VALID_BUS_TYPES = ("canfd", "can", "lin")


@dataclass(frozen=True)
class ScaffoldOptions:
    target_dir: Path
    name: str | None = None
    backend: str = "auto"
    bus: str = "canfd"
    ecu: str = "ecu"
    physical_id: int = 0x7E0
    response_id: int = 0x7E8
    functional_id: int = 0x7DF
    nad: int = 0x01
    dbc: str | None = None
    ldf: str | None = None
    force: bool = False


@dataclass(frozen=True)
class ScaffoldResult:
    root: Path
    bench_path: Path
    created: list[Path] = field(default_factory=list)
    skipped: list[Path] = field(default_factory=list)


def _discover_db_file(root: Path, suffix: str) -> str | None:
    """Find an existing .dbc/.ldf in root or root/db and return a POSIX relative path."""
    if not root.is_dir():
        return None
    for search_dir in (root, root / "db"):
        if not search_dir.is_dir():
            continue
        matches = sorted(
            p for p in search_dir.iterdir()
            if p.is_file() and p.suffix.lower() == suffix
        )
        if matches:
            rel = matches[0].relative_to(root).as_posix()
            return f"./{rel}" if not rel.startswith("./") else rel
    return None


def _render_bench_yaml(opts: ScaffoldOptions, project_name: str, dbc: str | None, ldf: str | None) -> str:
    if opts.bus == "lin":
        ldf_line = f"    ldf: {ldf}\n" if ldf else "    # ldf: ./db/bus.ldf\n"
        return (
            f"# OpenBusTest bench configuration for {project_name}\n"
            f"# Docs: run `obt info` to validate topology and driver status.\n"
            f"name: {project_name}\n\n"
            f"hardware:\n"
            f"  # Supported backends: auto | toomoss | vector | pcan | tsmaster\n"
            f"  backend: {opts.backend}\n"
            f"  # toomoss_model: 504\n\n"
            f"channels:\n"
            f"  main_lin:\n"
            f"    type: lin\n"
            f"    channel: 0\n"
            f"    baudrate: 19200\n"
            f"    master: true\n"
            f"    protocol: \"2.1\"\n"
            f"    # power: 12v  # Toomoss LIN power supply (0v | 5v | 12v)\n"
            f"{ldf_line}\n"
            f"ecus:\n"
            f"  {opts.ecu}:\n"
            f"    channel: main_lin\n"
            f"    protocol: lin\n"
            f"    nad: 0x{opts.nad:02X}\n"
        )

    is_fd = opts.bus == "canfd"
    dbc_line = f"    dbc: {dbc}\n" if dbc else "    # dbc: ./db/vehicle.dbc\n"
    fd_lines = (
        "    fd: true\n"
        "    brs: true\n"
        "    nominal_bitrate: 500000\n"
        "    data_bitrate: 2000000\n"
        if is_fd
        else (
            "    fd: false\n"
            "    nominal_bitrate: 500000\n"
        )
    )
    return (
        f"# OpenBusTest bench configuration for {project_name}\n"
        f"# Docs: run `obt info` to validate topology and driver status.\n"
        f"name: {project_name}\n\n"
        f"hardware:\n"
        f"  # Supported backends: auto | toomoss | vector | pcan | tsmaster\n"
        f"  backend: {opts.backend}\n"
        f"  # toomoss_model: 504\n\n"
        f"channels:\n"
        f"  main_can:\n"
        f"    type: can\n"
        f"    channel: 0\n"
        f"{fd_lines}"
        f"{dbc_line}"
        f"    # restbus:\n"
        f"    #   - message: VCU_PowerCmd\n"
        f"    #     period_ms: 50\n"
        f"    #     signals:\n"
        f"    #       VCU_PowerMode: IGN_ON\n\n"
        f"ecus:\n"
        f"  {opts.ecu}:\n"
        f"    channel: main_can\n"
        f"    physical_id: 0x{opts.physical_id:X}\n"
        f"    response_id: 0x{opts.response_id:X}\n"
        f"    functional_id: 0x{opts.functional_id:X}\n"
        f"    # seckey_dll: ./SecKey.dll\n"
        f"    # tester_present_ms: 2000\n"
    )


def _render_smoke_test(opts: ScaffoldOptions) -> str:
    if opts.bus == "lin":
        bus_example = (
            "# Example: LIN signal & frame testing (uncomment after adding an LDF)\n"
            "# def test_lin_signal_example(lin, step):\n"
            "#     with step(\"Read LIN frame\"):\n"
            "#         frame = lin.receive_frame(\"DoorStatus\", timeout_ms=200)\n"
            "#         assert frame is not None\n"
        )
    else:
        bus_example = (
            "# Example: CAN Restbus + signal wait (uncomment after adding a DBC)\n"
            "# def test_can_signal_example(can, step):\n"
            "#     with step(\"Send IGN_ON and wait for ECU awake\"):\n"
            "#         can.restbus.set_signal(\"VCU_PowerMode\", \"IGN_ON\")\n"
            "#         can.wait_signal(\"ECU_PowerState\", \"RUN\", timeout_ms=500)\n"
        )

    return (
        f'"""Starter OpenBusTest smoke suite for {opts.ecu}."""\n\n'
        f"from __future__ import annotations\n\n\n"
        f"def test_read_vin(uds, step):\n"
        f'    """Verify basic UDS communication by reading VIN (DID 0xF190)."""\n'
        f'    with step("Switch to default session (0x10 0x01)"):\n'
        f"        uds.session(0x01).expect_positive()\n\n"
        f'    with step("Read VIN (DID 0xF190)"):\n'
        f"        resp = uds.read_did(0xF190).expect_positive()\n"
        f"        assert len(resp.data) > 0\n\n\n"
        f"def test_read_dtcs(uds, step):\n"
        f'    """Read confirmed DTCs via UDS 0x19 0x02."""\n'
        f'    with step("Read DTCs (status mask 0xFF)"):\n'
        f"        dtcs = uds.read_dtcs(0xFF)\n"
        f"        assert isinstance(dtcs, list)\n\n\n"
        f"{bus_example}"
    )


def _render_agents_md(opts: ScaffoldOptions, project_name: str) -> str:
    return (
        f"# {project_name} — OpenBusTest Workspace\n\n"
        f"This folder is an ECU test suite powered by **OpenBusTest** (`obt` / `openbustest`).\n"
        f"No `.venv` or `pyproject.toml` is needed here — `obt` is installed globally.\n\n"
        f"## Layout\n\n"
        f"- `bench.yaml`: Hardware backend, CAN/LIN channels, DBC/LDF paths, and ECU UDS IDs.\n"
        f"- `db/`: Place `.dbc` / `.ldf` files here and reference them in `bench.yaml`.\n"
        f"- `test_*.py`: Standard `pytest` test suites using OpenBusTest fixtures.\n"
        f"- `runs/`: Auto-generated test results (`summary.json`, `evidence/*.json`, `traces/*.asc`, `report.html`).\n\n"
        f"## AI Testing Workflow\n\n"
        f"1. Inspect bench & driver: `obt info --json`\n"
        f"2. Search signals on demand (do NOT read raw DBC/LDF files directly):\n"
        f"   - `obt db search <keyword> --json`\n"
        f"   - `obt db msg <name_or_id> --json`\n"
        f"3. Write or edit `test_*.py` using built-in pytest fixtures:\n"
        f"   - `bench`: full session (`bench.can(name)`, `bench.lin(name)`, `bench.uds(name)`)\n"
        f"   - `can` / `lin` / `uds`: default channel / ECU shortcuts\n"
        f"   - `step`: `with step(\"description\"):` records timed steps into HTML report & failure evidence\n"
        f"4. Run tests: `obt run` (or `obt run test_smoke.py -k vin`)\n"
        f"5. Inspect failures: `obt evidence` or `obt evidence latest <case_name>`\n"
        f"6. Quick one-shot UDS probe: `obt probe uds {opts.ecu} \"22 F1 90\"`\n"
    )


def _render_gitignore() -> str:
    return (
        "runs/\n"
        "__pycache__/\n"
        ".pytest_cache/\n"
        "*.pyc\n"
    )


def scaffold_project(opts: ScaffoldOptions) -> ScaffoldResult:
    """Create a minimal, ready-to-run OpenBusTest ECU test directory."""
    backend = opts.backend.strip().lower()
    if backend not in VALID_BACKENDS:
        raise ValueError(f"Unsupported backend {opts.backend!r}. Expected one of: {', '.join(VALID_BACKENDS)}")

    bus = opts.bus.strip().lower()
    if bus not in VALID_BUS_TYPES:
        raise ValueError(f"Unsupported bus type {opts.bus!r}. Expected one of: {', '.join(VALID_BUS_TYPES)}")

    ecu_name = opts.ecu.strip()
    if not ecu_name:
        raise ValueError("ECU name cannot be empty")

    root = opts.target_dir.expanduser().resolve()
    root.mkdir(parents=True, exist_ok=True)
    (root / "db").mkdir(exist_ok=True)

    project_name = (opts.name or root.name or "ecu_bench").strip()
    dbc = opts.dbc or (_discover_db_file(root, ".dbc") if bus != "lin" else None)
    ldf = opts.ldf or (_discover_db_file(root, ".ldf") if bus == "lin" else None)

    normalized = ScaffoldOptions(
        target_dir=root,
        name=project_name,
        backend=backend,
        bus=bus,
        ecu=ecu_name,
        physical_id=parse_int(opts.physical_id),
        response_id=parse_int(opts.response_id),
        functional_id=parse_int(opts.functional_id),
        nad=parse_int(opts.nad),
        dbc=dbc,
        ldf=ldf,
        force=opts.force,
    )

    files: list[tuple[Path, str]] = [
        (root / "bench.yaml", _render_bench_yaml(normalized, project_name, dbc, ldf)),
        (root / "test_smoke.py", _render_smoke_test(normalized)),
        (root / "AGENTS.md", _render_agents_md(normalized, project_name)),
        (root / ".gitignore", _render_gitignore()),
    ]

    created: list[Path] = []
    skipped: list[Path] = []
    for path, content in files:
        if path.exists() and not normalized.force:
            skipped.append(path)
            continue
        path.write_text(content, encoding="utf-8")
        created.append(path)

    return ScaffoldResult(
        root=root,
        bench_path=root / "bench.yaml",
        created=created,
        skipped=skipped,
    )

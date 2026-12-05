# AGENTS.md — OpenBusTest

This repository is **OpenBusTest**, an AI-ready automotive bus automation testing platform built on `preset_rs` (Rust ABI v12) and `pytest`.

## Architecture

- `src/openbustest/driver/`: `preset_rs.py` (ctypes ABI v12 binding) and `security.py` (SecKey.dll).
- `src/openbustest/db/`: Offline DBC (`cantools`) and LDF (`ldfparser`) parsers, inspectors, and codecs.
- `src/openbustest/runtime/`:
  - `bench.py`: `bench.yaml` schema and loader (`BenchConfig`).
  - `transport.py`: `HardwareTransport` / `CanPort` / `LinPort` protocols and `PresetTransport` implementation.
  - `can_bus.py`: `CanBus` with background observer thread, bounded ring buffer, live DBC signal table, `wait_signal` / `wait_frame`, and `.asc` export.
  - `restbus.py`: Signal-level `RestbusSimulator` backed by Rust native `CanPeriodic`.
  - `lin_bus.py`: `LinBus` master/slave operations with LDF codec.
  - `uds.py`: `UdsClient` / `UdsResponse` with fluent `.expect_positive()` / `.expect_nrc()`, `unlock()`, `parse_dtcs()`, and `TesterPresent` keepalive.
  - `session.py`: Top-level `Bench` lifecycle manager.
- `src/openbustest/runner/`:
  - `evidence.py`: `RunRecorder`, `StepHelper`, failure bus-frame slicing (`evidence/*.json`), `summary.json`, and automatic HTML report generation.
  - `plugin.py`: `pytest11` plugin registering `--bench`, `--obt-runs-dir`, and fixtures (`bench`, `can`, `lin`, `uds`, `step`).
  - `report.py`: Standalone CANoe-style HTML report renderer.
- `src/openbustest/scaffold.py`: ECU test directory generator (`obt new` / TUI `/new`) creating `bench.yaml`, `db/`, `test_smoke.py`, `AGENTS.md`, and `.gitignore`.
- `src/openbustest/updater.py`: Self-updater querying GitHub Pages `version.json` / PEP 503 index (`obt update` / TUI `/update`, with detached Windows console replacement).
- `src/openbustest/cli.py`: `openbustest` (`obt`) CLI (`new`, `info`, `db search/msg`, `run`, `evidence`, `probe uds`, `update`, `tui`).
- `src/openbustest/tui.py`: Minimalist single-input `/` slash-command Textual TUI (`openbustest tui`, including `/new` and `/update`).

## Project & Test Suite Layout

- Keep this repository (`openbustest`) dedicated to the platform/framework itself. Do **not** place real-hardware ECU test cases inside `tests/` (which is reserved for offline framework unit tests).
- On a test bench machine, install `openbustest` once globally via `uv tool install --editable <repo>` and point `PRESET_RS_DLL` to a shared `preset_rs.dll`.
- Each ECU / vehicle test folder only needs its own files — **no** `pyproject.toml`, **no** `.venv`, and **no** duplicated DLLs:
  - `bench.yaml` (auto-discovered by `obt` / `openbustest`)
  - DBC / LDF files (and optional ECU-specific `SecKey.dll`)
  - `test_*.py` (`pytest` suites using `bench`, `can`, `lin`, `uds`, `step` fixtures)
  - `runs/` (auto-generated run artifacts, gitignored)

## AI Testing Workflow

1. Inspect bench topology: `openbustest info --bench bench.yaml --json`
2. Look up signals on demand (do NOT read huge raw DBC/LDF files directly):
   - `openbustest db search <keyword> --bench bench.yaml --json`
   - `openbustest db msg <name_or_id> --bench bench.yaml --json`
3. Author/edit standard `pytest` files using `bench`, `can`, `lin`, `uds`, `step` fixtures.
4. Execute: `openbustest run --bench bench.yaml <test_file>`
5. On failure, inspect concise decoded bus slices: `openbustest evidence` or `openbustest evidence <run_id> <case>`

## Verification (macOS / Linux)

```bash
uv run pytest tests/
uv run python -m compileall -q src tests
uv build
```

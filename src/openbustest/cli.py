"""Command-line interface for OpenBusTest (openbustest / obt)."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys
from typing import Any

import pytest

from openbustest import __version__
from openbustest.db import load_database
from openbustest.driver import preset_rs as pr
from openbustest.runtime.bench import BenchConfig, parse_int
from openbustest.runtime.session import Bench
from openbustest.scaffold import (
    VALID_BACKENDS,
    VALID_BUS_TYPES,
    ScaffoldOptions,
    scaffold_project,
)
from openbustest.updater import check_for_update, perform_update, resolve_index_url


def _default_bench_path(explicit: str | None) -> Path | None:
    if explicit:
        return Path(explicit).expanduser().resolve()
    env = os.environ.get("OPENBUSTEST_BENCH", "").strip()
    if env:
        return Path(env).expanduser().resolve()
    local = Path.cwd() / "bench.yaml"
    if local.is_file():
        return local.resolve()
    return None


def _load_databases_for_cli(db_path: str | None, bench_path: str | None) -> list[tuple[str, Any]]:
    if db_path:
        db = load_database(db_path)
        return [(Path(db.path).name, db)]
    bpath = _default_bench_path(bench_path)
    if bpath is None:
        raise SystemExit("Error: pass --db <file> or --bench <bench.yaml> (or place bench.yaml in cwd)")
    cfg = BenchConfig.from_file(bpath)
    dbs: list[tuple[str, Any]] = []
    for name, spec in cfg.can_channels.items():
        if spec.dbc:
            dbs.append((name, load_database(spec.dbc, encoding=spec.dbc_encoding)))
    for name, spec in cfg.lin_channels.items():
        if spec.ldf:
            dbs.append((name, load_database(spec.ldf, encoding=spec.ldf_encoding)))
    if not dbs:
        raise SystemExit(f"Error: no DBC/LDF databases configured in {bpath}")
    return dbs


def _cmd_info(args: argparse.Namespace) -> int:
    info: dict[str, Any] = {"driver": {}}
    try:
        pr.load()
        info["driver"] = {
            "loaded": True,
            "version": pr.version(),
            "abi_version": pr.abi_version(),
            "capabilities": pr.capability_names(),
        }
    except Exception as exc:
        info["driver"] = {
            "loaded": False,
            "error": str(exc),
        }

    bpath = _default_bench_path(args.bench)
    if bpath is not None:
        cfg = BenchConfig.from_file(bpath)
        info["bench"] = {
            "name": cfg.name,
            "path": str(bpath),
            "backend": cfg.hardware.backend,
            "can_channels": {
                k: {
                    "channel": v.channel,
                    "is_fd": v.is_fd,
                    "bitrate": v.nominal_bitrate,
                    "data_bitrate": v.data_bitrate if v.is_fd else None,
                    "dbc": v.dbc,
                    "restbus_count": len(v.restbus),
                }
                for k, v in cfg.can_channels.items()
            },
            "lin_channels": {
                k: {
                    "channel": v.channel,
                    "baudrate": v.baudrate,
                    "master": v.master,
                    "ldf": v.ldf,
                }
                for k, v in cfg.lin_channels.items()
            },
            "ecus": {
                k: {
                    "channel": v.channel,
                    "protocol": v.protocol,
                    "physical_id": f"0x{v.physical_id:X}" if v.protocol == "can" else None,
                    "response_id": f"0x{v.response_id:X}" if v.protocol == "can" else None,
                    "nad": f"0x{v.nad:02X}" if v.protocol == "lin" else None,
                    "seckey_dll": v.seckey_dll,
                }
                for k, v in cfg.ecus.items()
            },
        }

    if args.json:
        print(json.dumps(info, ensure_ascii=False, indent=2))
        return 0

    drv = info["driver"]
    if drv.get("loaded"):
        print(f"preset_rs : v{drv['version']} (ABI v{drv['abi_version']})")
        print(f"backends  : {', '.join(drv['capabilities']) or 'none'}")
    else:
        print(f"preset_rs : not loaded ({drv.get('error')})")

    if "bench" in info:
        b = info["bench"]
        print(f"\nBench     : {b['name']} ({b['path']})")
        print(f"Hardware  : {b['backend']}")
        for name, ch in b["can_channels"].items():
            mode = f"CAN-FD {ch['bitrate']//1000}/{ch['data_bitrate']//1000}k" if ch["is_fd"] else f"CAN {ch['bitrate']//1000}k"
            print(f"  CAN [{name}] ch={ch['channel']} {mode} dbc={ch['dbc'] or '-'}")
        for name, ch in b["lin_channels"].items():
            print(f"  LIN [{name}] ch={ch['channel']} {ch['baudrate']}bps ldf={ch['ldf'] or '-'}")
        for name, ecu in b["ecus"].items():
            addr = f"{ecu['physical_id']}->{ecu['response_id']}" if ecu["protocol"] == "can" else f"NAD={ecu['nad']}"
            print(f"  ECU [{name}] via {ecu['channel']} ({ecu['protocol'].upper()}) {addr}")
    else:
        print("\nBench     : none (pass --bench bench.yaml)")
    return 0


def _cmd_db_search(args: argparse.Namespace) -> int:
    dbs = _load_databases_for_cli(args.db, args.bench)
    results: list[dict[str, Any]] = []
    for source, db in dbs:
        res = db.inspect(query=args.query, limit=args.limit)
        results.append({"source": source, **res})
    if args.json:
        print(json.dumps(results, ensure_ascii=False, indent=2))
        return 0
    for block in results:
        items = block.get("messages") or block.get("frames") or []
        print(f"[{block['source']}] ({block['kind']}) {len(items)} matches:")
        for item in items:
            id_hex = item.get("can_id_hex") or item.get("frame_id_hex") or ""
            sigs = item.get("matched_signals")
            suffix = f"  signals={sigs}" if sigs else ""
            print(f"  {id_hex:>10}  {item['name']} (len={item.get('length')}){suffix}")
    return 0


def _cmd_db_msg(args: argparse.Namespace) -> int:
    dbs = _load_databases_for_cli(args.db, args.bench)
    for source, db in dbs:
        try:
            res = db.inspect(message=args.target)
            payload = {"source": source, **res}
            if args.json:
                print(json.dumps(payload, ensure_ascii=False, indent=2))
            else:
                msg = res.get("message") or res.get("frame") or {}
                id_hex = msg.get("can_id_hex") or msg.get("frame_id_hex") or ""
                print(f"[{source}] {msg.get('name')} ({id_hex}, len={msg.get('length')})")
                for sig in msg.get("signals") or []:
                    unit = f" {sig['unit']}" if sig.get("unit") else ""
                    choices = f" choices={sig['choices']}" if sig.get("choices") else ""
                    print(f"  - {sig['name']} (start={sig.get('start_bit', sig.get('bit_offset'))}, len={sig.get('length', sig.get('width'))}){unit}{choices}")
            return 0
        except KeyError:
            continue
    print(f"Error: message/frame {args.target!r} not found in any configured database", file=sys.stderr)
    return 1


def _cmd_run(args: argparse.Namespace) -> int:
    bpath = _default_bench_path(args.bench)
    pytest_args: list[str] = []
    if bpath is not None:
        pytest_args.extend(["--bench", str(bpath)])
    if args.runs_dir:
        pytest_args.extend(["--obt-runs-dir", args.runs_dir])
    if args.no_report:
        pytest_args.append("--obt-no-report")
    pytest_args.extend(args.pytest_args)
    return int(pytest.main(pytest_args))


def _resolve_run_dir(runs_dir: str, run_id: str | None) -> Path:
    root = Path(runs_dir).expanduser().resolve()
    if run_id:
        candidate = root / run_id
        if candidate.is_dir():
            return candidate
        raise SystemExit(f"Error: run directory not found: {candidate}")
    latest = root / "latest.json"
    if latest.is_file():
        data = json.loads(latest.read_text(encoding="utf-8"))
        return Path(data["run_dir"])
    raise SystemExit(f"Error: no runs found in {root}")


def _cmd_evidence(args: argparse.Namespace) -> int:
    run_dir = _resolve_run_dir(args.runs_dir, args.run_id)
    summary_path = run_dir / "summary.json"
    if not summary_path.is_file():
        raise SystemExit(f"Error: summary.json not found in {run_dir}")
    summary = json.loads(summary_path.read_text(encoding="utf-8"))

    if args.case:
        needle = args.case.lower()
        matches = [
            c for c in summary.get("cases", [])
            if needle in c["nodeid"].lower() or needle in c["name"].lower()
        ]
        if not matches:
            raise SystemExit(f"Error: no case matching {args.case!r} in run {summary['run_id']}")
        target = matches[0]
        if not target.get("evidence"):
            print(json.dumps(target, ensure_ascii=False, indent=2))
            return 0
        ev_path = run_dir / target["evidence"]
        print(ev_path.read_text(encoding="utf-8"))
        return 0

    if args.json:
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        return 0

    st = summary["stats"]
    print(f"Run     : {summary['run_id']} ({summary['bench']})")
    print(f"Result  : {st['passed']} passed, {st['failed']} failed, {st['errors']} errors, {st['skipped']} skipped ({summary['duration_s']}s)")
    print(f"Report  : {summary['report_html']}")
    failed = [c for c in summary.get("cases", []) if c["verdict"] in ("fail", "error")]
    if failed:
        print("\nFailed cases:")
        for c in failed:
            print(f"  - {c['nodeid']}: {c.get('error')}")
            if c.get("evidence"):
                print(f"    evidence: {run_dir / c['evidence']}")
    return 0


def _cmd_probe_uds(args: argparse.Namespace) -> int:
    bpath = _default_bench_path(args.bench)
    if bpath is None:
        raise SystemExit("Error: pass --bench <bench.yaml> for hardware probe")
    with Bench.from_file(bpath) as bench:
        client = bench.uds(args.ecu)
        resp = client.request(args.pdu, functional=args.functional)
        out = {
            "ecu": client.name,
            "request": resp.request_hex,
            "response": resp.hex,
            "outcome": resp.outcome,
            "nrc": f"0x{resp.nrc:02X}" if resp.nrc is not None else None,
            "nrc_name": resp.nrc_name,
            "elapsed_ms": round(resp.elapsed_ms, 2),
        }
        print(json.dumps(out, ensure_ascii=False, indent=2))
        return 0 if resp.ok else 1


def _prompt_with_default(label: str, default: str) -> str:
    raw = input(f"{label} [{default}]: ").strip()
    return raw if raw else default


def _cmd_new(args: argparse.Namespace) -> int:
    target = Path(args.path).expanduser()
    backend = args.backend
    bus = args.bus
    ecu = args.ecu
    req_id = args.req_id
    resp_id = args.resp_id
    func_id = args.func_id
    nad = args.nad

    if args.interactive:
        print("OpenBusTest interactive project setup (press Enter to keep defaults):")
        backend = _prompt_with_default(f"Hardware backend ({'/'.join(VALID_BACKENDS[:-1])})", backend)
        bus = _prompt_with_default(f"Bus type ({'/'.join(VALID_BUS_TYPES)})", bus)
        ecu = _prompt_with_default("Primary ECU name", ecu)
        if bus.strip().lower() == "lin":
            nad = _prompt_with_default("ECU LIN NAD (hex)", nad)
        else:
            req_id = _prompt_with_default("UDS physical request ID (hex)", req_id)
            resp_id = _prompt_with_default("UDS response ID (hex)", resp_id)

    try:
        res = scaffold_project(
            ScaffoldOptions(
                target_dir=target,
                name=args.name,
                backend=backend,
                bus=bus,
                ecu=ecu,
                physical_id=parse_int(req_id),
                response_id=parse_int(resp_id),
                functional_id=parse_int(func_id),
                nad=parse_int(nad),
                dbc=args.dbc,
                ldf=args.ldf,
                force=args.force,
            )
        )
    except ValueError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    print(f"Initialized OpenBusTest project in {res.root}")
    for path in res.created:
        print(f"  + {path.relative_to(res.root).as_posix()}")
    for path in res.skipped:
        print(f"  = {path.relative_to(res.root).as_posix()} (exists, skipped; use --force to overwrite)")

    print("\nNext steps:")
    if res.root != Path.cwd().resolve():
        print(f"  cd {args.path}")
    print("  1. Put your .dbc / .ldf in db/ and update bench.yaml")
    print("  2. obt info")
    print("  3. obt run   (or `obt tui` for interactive slash commands)")
    return 0


def _cmd_update(args: argparse.Namespace) -> int:
    info = None
    if not (args.force and not args.check):
        try:
            info = check_for_update(version_url=args.version_url, index_url=args.index_url)
        except RuntimeError as exc:
            if not args.force:
                print(f"Error: {exc}", file=sys.stderr)
                return 1
            print(f"Warning: {exc} (continuing because --force was set)", file=sys.stderr)

    if args.check:
        assert info is not None
        if args.json:
            print(
                json.dumps(
                    {
                        "current_version": info.current_version,
                        "latest_version": info.latest_version,
                        "update_available": info.update_available,
                        "index_url": info.index_url,
                        "release_url": info.release_url,
                        "published_at": info.published_at,
                    },
                    ensure_ascii=False,
                    indent=2,
                )
            )
            return 0
        print(f"Current : v{info.current_version}")
        print(f"Latest  : v{info.latest_version}")
        print(f"Index   : {info.index_url}")
        if info.update_available:
            print("Status  : update available — run `obt update` to install")
        else:
            print("Status  : already up to date")
        return 0

    if info is not None and not info.update_available and not args.force:
        print(f"OpenBusTest is already up to date (v{info.current_version}). Use --force to reinstall.")
        return 0

    target_index = resolve_index_url(args.index_url or (info.index_url if info else None))
    if info is not None:
        print(f"Updating OpenBusTest: v{info.current_version} -> v{info.latest_version}")
    else:
        print(f"Reinstalling OpenBusTest from {target_index}")

    try:
        res = perform_update(index_url=target_index)
    except RuntimeError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    if res.stdout:
        print(res.stdout.rstrip())
    if res.stderr:
        print(res.stderr.rstrip(), file=sys.stderr)
    print(res.message)
    return 0 if res.updated else (res.returncode or 1)


def _cmd_tui(args: argparse.Namespace) -> int:
    from openbustest.tui import launch_tui

    bpath = _default_bench_path(args.bench)
    return launch_tui(runs_dir=args.runs_dir, bench_path=bpath)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="openbustest",
        description="OpenBusTest: AI-ready automotive bus automation testing platform.",
    )
    parser.add_argument("-V", "--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    p_info = sub.add_parser("info", help="Show preset_rs driver status and bench.yaml topology")
    p_info.add_argument("--bench", default=None, help="Path to bench.yaml")
    p_info.add_argument("--json", action="store_true", help="Output JSON")
    p_info.set_defaults(func=_cmd_info)

    p_db = sub.add_parser("db", help="Inspect DBC/LDF databases without loading full files into context")
    db_sub = p_db.add_subparsers(dest="db_cmd", required=True)

    p_db_search = db_sub.add_parser("search", help="Search messages and signals by keyword")
    p_db_search.add_argument("query", help="Keyword or hex ID")
    p_db_search.add_argument("--db", default=None, help="Direct path to DBC/LDF file")
    p_db_search.add_argument("--bench", default=None, help="Path to bench.yaml")
    p_db_search.add_argument("--limit", type=int, default=30)
    p_db_search.add_argument("--json", action="store_true")
    p_db_search.set_defaults(func=_cmd_db_search)

    p_db_msg = db_sub.add_parser("msg", help="Show full signal layout of a message/frame")
    p_db_msg.add_argument("target", help="Message/frame name or ID (e.g. 0x123)")
    p_db_msg.add_argument("--db", default=None, help="Direct path to DBC/LDF file")
    p_db_msg.add_argument("--bench", default=None, help="Path to bench.yaml")
    p_db_msg.add_argument("--json", action="store_true")
    p_db_msg.set_defaults(func=_cmd_db_msg)

    p_run = sub.add_parser("run", help="Run pytest suite against bench.yaml and emit evidence + HTML report")
    p_run.add_argument("--bench", default=None, help="Path to bench.yaml")
    p_run.add_argument("--runs-dir", default="runs", help="Artifact output directory")
    p_run.add_argument("--no-report", action="store_true", help="Disable run artifact generation")
    p_run.add_argument("pytest_args", nargs=argparse.REMAINDER, help="Extra arguments forwarded to pytest")
    p_run.set_defaults(func=_cmd_run)

    p_ev = sub.add_parser("evidence", help="Show run summary or detailed failure evidence slice")
    p_ev.add_argument("run_id", nargs="?", default=None, help="Run ID (default: latest)")
    p_ev.add_argument("case", nargs="?", default=None, help="Optional case name/nodeid substring")
    p_ev.add_argument("--runs-dir", default="runs")
    p_ev.add_argument("--json", action="store_true")
    p_ev.set_defaults(func=_cmd_evidence)

    p_probe = sub.add_parser("probe", help="One-shot interactive hardware probe")
    probe_sub = p_probe.add_subparsers(dest="probe_cmd", required=True)
    p_probe_uds = probe_sub.add_parser("uds", help="Send a single UDS request to an ECU")
    p_probe_uds.add_argument("ecu", help="ECU name from bench.yaml")
    p_probe_uds.add_argument("pdu", help="Hex PDU, e.g. '22 F1 90'")
    p_probe_uds.add_argument("--bench", default=None)
    p_probe_uds.add_argument("--functional", action="store_true")
    p_probe_uds.set_defaults(func=_cmd_probe_uds)

    p_new = sub.add_parser("new", help="Scaffold a ready-to-run ECU test directory (bench.yaml, test_smoke.py, AGENTS.md)")
    p_new.add_argument("path", nargs="?", default=".", help="Target directory (default: current directory)")
    p_new.add_argument("--name", default=None, help="Bench name (default: directory name)")
    p_new.add_argument("--backend", default="auto", choices=VALID_BACKENDS, help="Hardware backend (default: auto)")
    p_new.add_argument("--bus", default="canfd", choices=VALID_BUS_TYPES, help="Primary bus template (default: canfd)")
    p_new.add_argument("--ecu", default="ecu", help="Primary ECU name in bench.yaml (default: ecu)")
    p_new.add_argument("--req-id", default="0x7E0", help="UDS physical request CAN ID (default: 0x7E0)")
    p_new.add_argument("--resp-id", default="0x7E8", help="UDS response CAN ID (default: 0x7E8)")
    p_new.add_argument("--func-id", default="0x7DF", help="UDS functional CAN ID (default: 0x7DF)")
    p_new.add_argument("--nad", default="0x01", help="LIN UDS NAD (default: 0x01)")
    p_new.add_argument("--dbc", default=None, help="Optional DBC path for bench.yaml")
    p_new.add_argument("--ldf", default=None, help="Optional LDF path for bench.yaml")
    p_new.add_argument("-i", "--interactive", action="store_true", help="Prompt interactively for bench settings")
    p_new.add_argument("--force", action="store_true", help="Overwrite existing scaffold files")
    p_new.set_defaults(func=_cmd_new)

    p_update = sub.add_parser("update", help="Check for and install the latest OpenBusTest release via uv")
    p_update.add_argument("--check", action="store_true", help="Only check remote version without installing")
    p_update.add_argument("--force", action="store_true", help="Force reinstall even if already on latest version")
    p_update.add_argument("--index-url", default=None, help="Override PEP 503 package index URL")
    p_update.add_argument("--version-url", default=None, help="Override remote version.json URL")
    p_update.add_argument("--json", action="store_true", help="Output JSON (used with --check)")
    p_update.set_defaults(func=_cmd_update)

    p_tui = sub.add_parser("tui", help="Launch interactive terminal dashboard for runs, evidence, and bench")
    p_tui.add_argument("--runs-dir", default="runs", help="Directory containing run outputs")
    p_tui.add_argument("--bench", default=None, help="Optional path to bench.yaml")
    p_tui.set_defaults(func=_cmd_tui)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())

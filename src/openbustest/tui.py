"""Codex / Claude Code style single-input slash-command TUI for OpenBusTest."""

from __future__ import annotations

from dataclasses import dataclass
import argparse
import json
from pathlib import Path
import shlex
import subprocess
import sys
from typing import Any
import webbrowser

from rich.panel import Panel
from rich.table import Table
from rich.text import Text
from textual import events
from textual.app import App, ComposeResult
from textual.containers import Vertical
from textual.widgets import Input, OptionList, RichLog, Static
from textual.widgets.option_list import Option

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


@dataclass(frozen=True)
class SlashCommand:
    name: str
    usage: str
    description: str
    needs_args: bool = False


COMMANDS: list[SlashCommand] = [
    SlashCommand("/new", "/new [dir] [opts]", "Create a starter ECU test project (bench.yaml + smoke test)"),
    SlashCommand("/info", "/info", "Show preset_rs driver & bench.yaml topology"),
    SlashCommand("/bench", "/bench <path>", "Switch active bench.yaml configuration", needs_args=True),
    SlashCommand("/db", "/db <keyword>", "Search messages & signals in DBC/LDF", needs_args=True),
    SlashCommand("/msg", "/msg <name_or_id>", "Inspect full signal layout of a message", needs_args=True),
    SlashCommand("/run", "/run [pytest_args]", "Run pytest suite against active bench"),
    SlashCommand("/runs", "/runs", "List recent test runs in runs/"),
    SlashCommand("/evidence", "/evidence [case]", "Show failure summary or decoded bus slice"),
    SlashCommand("/report", "/report [run_id]", "Open CANoe-style HTML report in browser"),
    SlashCommand("/probe", "/probe <ecu> <hex_pdu>", "Send one-shot UDS probe request", needs_args=True),
    SlashCommand("/update", "/update [--check|--force]", "Check for and install OpenBusTest updates via uv"),
    SlashCommand("/clear", "/clear", "Clear terminal output"),
    SlashCommand("/help", "/help", "Show all slash commands"),
    SlashCommand("/quit", "/quit", "Exit OpenBusTest"),
]


def discover_runs(runs_dir: Path) -> list[tuple[str, Path, dict[str, Any]]]:
    if not runs_dir.is_dir():
        return []
    items: list[tuple[str, Path, dict[str, Any]]] = []
    for child in runs_dir.iterdir():
        summary_path = child / "summary.json"
        if not child.is_dir() or not summary_path.is_file():
            continue
        try:
            data = json.loads(summary_path.read_text(encoding="utf-8"))
        except Exception:
            continue
        items.append((str(data.get("run_id", child.name)), child, data))
    items.sort(key=lambda x: x[0], reverse=True)
    return items


class OpenBusTestTUI(App[None]):
    """Minimalist single-input slash-command TUI inspired by Claude Code / Codex."""

    CSS = """
    Screen {
        layout: vertical;
        background: $background;
    }
    #status-bar {
        height: 1;
        background: $surface;
        color: $text-muted;
        padding: 0 2;
    }
    #stream {
        height: 1fr;
        padding: 1 2;
        background: $background;
        scrollbar-size-vertical: 1;
    }
    #prompt-dock {
        height: auto;
        dock: bottom;
        padding: 0 2 1 2;
    }
    #slash-menu {
        display: none;
        max-height: 12;
        margin-bottom: 1;
        border: round $primary;
        background: $surface;
    }
    #slash-menu.visible {
        display: block;
    }
    #cmd-input {
        border: round $accent;
        background: $surface;
        padding: 0 1;
    }
    #hint-line {
        height: 1;
        color: $text-muted;
        padding: 0 1;
    }
    """

    def __init__(
        self,
        *,
        runs_dir: str | Path = "runs",
        bench_path: str | Path | None = None,
    ) -> None:
        super().__init__()
        self.runs_dir = Path(runs_dir).expanduser().resolve()
        self.bench_path = Path(bench_path).expanduser().resolve() if bench_path else None
        self._filtered_cmds: list[SlashCommand] = []
        self._suppress_menu_once: bool = False
        self._history: list[str] = []
        self._history_idx: int = -1

    def compose(self) -> ComposeResult:
        yield Static("", id="status-bar")
        yield RichLog(id="stream", highlight=True, markup=True, wrap=True)
        with Vertical(id="prompt-dock"):
            yield OptionList(id="slash-menu")
            yield Input(placeholder="Type / for commands (e.g. /runs, /evidence, /run, /db)...", id="cmd-input")
            yield Static("  / commands  •  ↑↓ select  •  Tab complete  •  Enter run  •  Esc dismiss  •  Ctrl+C quit", id="hint-line")

    def on_mount(self) -> None:
        self._update_status_bar()
        stream = self.query_one("#stream", RichLog)
        stream.write(
            Panel.fit(
                f"[bold cyan]OpenBusTest[/bold cyan]  [dim]v{__version__}[/dim]\n"
                "[dim]AI-ready automotive bus automation testing platform (preset_rs ABI v12 + pytest)[/dim]\n"
                "Type [bold yellow]/[/bold yellow] to browse commands, or [bold yellow]/help[/bold yellow] to list all.",
                border_style="cyan",
            )
        )
        self.query_one("#cmd-input", Input).focus()

    def _update_status_bar(self) -> None:
        bench_label = self.bench_path.name if self.bench_path and self.bench_path.is_file() else "no bench"
        runs = discover_runs(self.runs_dir)
        if runs:
            latest_id, _, s = runs[0]
            st = s.get("stats", {})
            failed = int(st.get("failed", 0)) + int(st.get("errors", 0))
            badge = f"[red]{st.get('passed', 0)}/{st.get('total', 0)} FAIL[/red]" if failed else f"[green]{st.get('passed', 0)}/{st.get('total', 0)} PASS[/green]"
            run_str = f"latest: {latest_id} ({badge})"
        else:
            run_str = "no runs yet"
        self.query_one("#status-bar", Static).update(
            f"[bold cyan]OpenBusTest[/bold cyan]  │  bench: [bold]{bench_label}[/bold]  │  {run_str}"
        )

    # ---- Slash command popup & keyboard handling ----

    def _refresh_slash_menu(self, text: str) -> None:
        menu = self.query_one("#slash-menu", OptionList)
        stripped = text.lstrip()
        # Show popup only while typing the command token itself (before first space)
        if not stripped.startswith("/") or " " in stripped:
            menu.remove_class("visible")
            self._filtered_cmds = []
            return

        prefix = stripped.lower()
        matches = [c for c in COMMANDS if c.name.startswith(prefix)]
        self._filtered_cmds = matches
        menu.clear_options()
        if not matches:
            menu.remove_class("visible")
            return

        for cmd in matches:
            label = Text()
            label.append(f"{cmd.usage:<24}", style="bold cyan")
            label.append(cmd.description, style="dim")
            menu.add_option(Option(label, id=cmd.name))
        menu.highlighted = 0
        menu.add_class("visible")

    def on_input_changed(self, event: Input.Changed) -> None:
        if event.input.id == "cmd-input":
            if self._suppress_menu_once:
                self._suppress_menu_once = False
                return
            self._refresh_slash_menu(event.value)

    def _apply_highlighted_command(self, *, execute_if_ready: bool) -> bool:
        menu = self.query_one("#slash-menu", OptionList)
        if not menu.has_class("visible") or not self._filtered_cmds:
            return False
        idx = menu.highlighted if menu.highlighted is not None else 0
        if not (0 <= idx < len(self._filtered_cmds)):
            return False
        cmd = self._filtered_cmds[idx]
        inp = self.query_one("#cmd-input", Input)
        menu.remove_class("visible")
        self._filtered_cmds = []
        if cmd.needs_args or not execute_if_ready:
            self._suppress_menu_once = True
            inp.value = cmd.name + (" " if cmd.needs_args else "")
            inp.cursor_position = len(inp.value)
            return True
        inp.value = ""
        self._dispatch(cmd.name)
        return True

    def on_key(self, event: events.Key) -> None:
        menu = self.query_one("#slash-menu", OptionList)
        inp = self.query_one("#cmd-input", Input)
        menu_open = menu.has_class("visible") and bool(self._filtered_cmds)

        if event.key == "escape" and menu_open:
            menu.remove_class("visible")
            self._filtered_cmds = []
            event.stop()
            return

        if event.key == "down":
            if menu_open:
                cur = menu.highlighted or 0
                menu.highlighted = (cur + 1) % len(self._filtered_cmds)
                event.stop()
            elif self._history and inp.has_focus:
                if self._history_idx < len(self._history) - 1:
                    self._history_idx += 1
                    inp.value = self._history[self._history_idx]
                    inp.cursor_position = len(inp.value)
                else:
                    self._history_idx = len(self._history)
                    inp.value = ""
                event.stop()
            return

        if event.key == "up":
            if menu_open:
                cur = menu.highlighted or 0
                menu.highlighted = (cur - 1) % len(self._filtered_cmds)
                event.stop()
            elif self._history and inp.has_focus:
                if self._history_idx == -1:
                    self._history_idx = len(self._history) - 1
                elif self._history_idx > 0:
                    self._history_idx -= 1
                inp.value = self._history[self._history_idx]
                inp.cursor_position = len(inp.value)
                event.stop()
            return

        if event.key == "tab" and menu_open:
            self._apply_highlighted_command(execute_if_ready=False)
            event.stop()
            event.prevent_default()
            return

    def on_option_list_option_selected(self, event: OptionList.OptionSelected) -> None:
        if event.option_list.id == "slash-menu":
            self._apply_highlighted_command(execute_if_ready=True)
            self.query_one("#cmd-input", Input).focus()

    def on_input_submitted(self, event: Input.Submitted) -> None:
        if event.input.id != "cmd-input":
            return
        raw = event.value.strip()
        menu = self.query_one("#slash-menu", OptionList)
        # If user typed a partial slash prefix and hit Enter while menu is open, apply selection
        if menu.has_class("visible") and self._filtered_cmds:
            exact = any(c.name == raw.lower() for c in self._filtered_cmds)
            if not exact:
                self._apply_highlighted_command(execute_if_ready=True)
                return
            menu.remove_class("visible")
            self._filtered_cmds = []

        event.input.value = ""
        if not raw:
            return
        self._history.append(raw)
        self._history_idx = -1
        self._dispatch(raw)

    # ---- Command dispatch ----

    def _dispatch(self, line: str) -> None:
        stream = self.query_one("#stream", RichLog)
        stream.write(Text(f"\n› {line}", style="bold white"))

        try:
            parts = shlex.split(line)
        except ValueError as exc:
            stream.write(f"[red]Syntax error:[/red] {exc}")
            return
        if not parts:
            return

        cmd = parts[0].lower()
        if not cmd.startswith("/"):
            stream.write("[dim]Tip: commands start with '/'. Type /help to see all commands.[/dim]")
            return
        args = parts[1:]

        handlers = {
            "/new": self._cmd_new,
            "/help": self._cmd_help,
            "/clear": self._cmd_clear,
            "/quit": self._cmd_quit,
            "/exit": self._cmd_quit,
            "/info": self._cmd_info,
            "/bench": self._cmd_bench,
            "/db": self._cmd_db,
            "/msg": self._cmd_msg,
            "/runs": self._cmd_runs,
            "/evidence": self._cmd_evidence,
            "/report": self._cmd_report,
            "/run": self._cmd_run,
            "/probe": self._cmd_probe,
            "/update": self._cmd_update,
        }
        fn = handlers.get(cmd)
        if fn is None:
            stream.write(f"[red]Unknown command:[/red] {cmd}  [dim](type /help)[/dim]")
            return
        try:
            fn(args)
        except Exception as exc:
            stream.write(f"[bold red]Error:[/bold red] {type(exc).__name__}: {exc}")
        self._update_status_bar()

    def _cmd_help(self, _args: list[str]) -> None:
        tbl = Table(box=None, show_header=False, pad_edge=False)
        tbl.add_column("Command", style="bold cyan", width=24)
        tbl.add_column("Description", style="dim")
        for c in COMMANDS:
            tbl.add_row(c.usage, c.description)
        self.query_one("#stream", RichLog).write(tbl)

    def _cmd_clear(self, _args: list[str]) -> None:
        self.query_one("#stream", RichLog).clear()

    def _cmd_quit(self, _args: list[str]) -> None:
        self.exit()

    def _cmd_new(self, args: list[str]) -> None:
        stream = self.query_one("#stream", RichLog)

        class _SilentParser(argparse.ArgumentParser):
            def error(self, message: str) -> None:
                raise ValueError(message)

        parser = _SilentParser(prog="/new", add_help=False)
        parser.add_argument("path", nargs="?", default=".")
        parser.add_argument("--name", default=None)
        parser.add_argument("--backend", default="auto", choices=VALID_BACKENDS)
        parser.add_argument("--bus", default="canfd", choices=VALID_BUS_TYPES)
        parser.add_argument("--ecu", default="ecu")
        parser.add_argument("--req-id", default="0x7E0")
        parser.add_argument("--resp-id", default="0x7E8")
        parser.add_argument("--func-id", default="0x7DF")
        parser.add_argument("--nad", default="0x01")
        parser.add_argument("--dbc", default=None)
        parser.add_argument("--ldf", default=None)
        parser.add_argument("--force", action="store_true")

        ns = parser.parse_args(args)
        res = scaffold_project(
            ScaffoldOptions(
                target_dir=Path(ns.path),
                name=ns.name,
                backend=ns.backend,
                bus=ns.bus,
                ecu=ns.ecu,
                physical_id=parse_int(ns.req_id),
                response_id=parse_int(ns.resp_id),
                functional_id=parse_int(ns.func_id),
                nad=parse_int(ns.nad),
                dbc=ns.dbc,
                ldf=ns.ldf,
                force=ns.force,
            )
        )

        self.bench_path = res.bench_path
        self.runs_dir = res.root / "runs"

        stream.write(f"[green]Initialized project[/green] in [bold]{res.root}[/bold]")
        for path in res.created:
            stream.write(f"  [green]+[/green] {path.relative_to(res.root).as_posix()}")
        for path in res.skipped:
            stream.write(f"  [yellow]=[/yellow] {path.relative_to(res.root).as_posix()} [dim](exists, skipped)[/dim]")
        stream.write(
            f"[dim]Active bench switched to {res.bench_path}. "
            f"Drop your .dbc/.ldf into db/, then try /info or /run.[/dim]"
        )

    def _cmd_bench(self, args: list[str]) -> None:
        stream = self.query_one("#stream", RichLog)
        if not args:
            stream.write(f"Current bench: [bold]{self.bench_path or 'none'}[/bold]")
            return
        path = Path(args[0]).expanduser().resolve()
        cfg = BenchConfig.from_file(path)
        self.bench_path = path
        stream.write(
            f"[green]Loaded bench[/green] [bold]{cfg.name}[/bold] "
            f"(CAN={len(cfg.can_channels)}, LIN={len(cfg.lin_channels)}, ECUs={len(cfg.ecus)})"
        )

    def _cmd_info(self, _args: list[str]) -> None:
        stream = self.query_one("#stream", RichLog)
        try:
            pr.load()
            stream.write(f"[green]preset_rs[/green]: v{pr.version()} (ABI v{pr.abi_version()})  backends={', '.join(pr.capability_names())}")
        except Exception as exc:
            stream.write(f"[yellow]preset_rs[/yellow]: not loaded ({exc})")

        if not self.bench_path or not self.bench_path.is_file():
            stream.write("[dim]No bench.yaml loaded. Use /bench <path> to load one.[/dim]")
            return
        cfg = BenchConfig.from_file(self.bench_path)
        tbl = Table(title=f"Bench: {cfg.name} ({cfg.hardware.backend})", box=None, pad_edge=False)
        tbl.add_column("Type", style="cyan", width=6)
        tbl.add_column("Name", style="bold")
        tbl.add_column("Details")
        for name, ch in cfg.can_channels.items():
            mode = f"CAN-FD {ch.nominal_bitrate//1000}/{ch.data_bitrate//1000}k" if ch.is_fd else f"CAN {ch.nominal_bitrate//1000}k"
            tbl.add_row("CAN", name, f"ch={ch.channel} {mode} dbc={Path(ch.dbc).name if ch.dbc else '-'} restbus={len(ch.restbus)}")
        for name, ch in cfg.lin_channels.items():
            tbl.add_row("LIN", name, f"ch={ch.channel} {ch.baudrate}bps {'Master' if ch.master else 'Slave'} ldf={Path(ch.ldf).name if ch.ldf else '-'}")
        for name, ecu in cfg.ecus.items():
            addr = f"0x{ecu.physical_id:X}->0x{ecu.response_id:X}" if ecu.protocol == "can" else f"NAD=0x{ecu.nad:02X}"
            tbl.add_row("ECU", name, f"via {ecu.channel} ({ecu.protocol.upper()}) {addr}")
        stream.write(tbl)

    def _load_bench_dbs(self) -> list[tuple[str, Any]]:
        if not self.bench_path or not self.bench_path.is_file():
            raise RuntimeError("No bench.yaml loaded. Use /bench <path> first.")
        cfg = BenchConfig.from_file(self.bench_path)
        dbs: list[tuple[str, Any]] = []
        for name, spec in cfg.can_channels.items():
            if spec.dbc:
                dbs.append((name, load_database(spec.dbc, encoding=spec.dbc_encoding)))
        for name, spec in cfg.lin_channels.items():
            if spec.ldf:
                dbs.append((name, load_database(spec.ldf, encoding=spec.ldf_encoding)))
        if not dbs:
            raise RuntimeError("No DBC/LDF databases configured in active bench.yaml")
        return dbs

    def _cmd_db(self, args: list[str]) -> None:
        stream = self.query_one("#stream", RichLog)
        if not args:
            stream.write("[yellow]Usage:[/yellow] /db <keyword>")
            return
        query = " ".join(args)
        tbl = Table(title=f"DB Search: {query}", box=None, pad_edge=False)
        tbl.add_column("Channel", style="cyan")
        tbl.add_column("ID", style="yellow")
        tbl.add_column("Message / Frame", style="bold")
        tbl.add_column("Matched Signals")
        count = 0
        for ch_name, db in self._load_bench_dbs():
            res = db.inspect(query=query, limit=30)
            for item in res.get("messages") or res.get("frames") or []:
                count += 1
                tbl.add_row(
                    ch_name,
                    str(item.get("can_id_hex") or item.get("frame_id_hex") or ""),
                    str(item.get("name", "")),
                    ", ".join(item.get("matched_signals") or []),
                )
        if count == 0:
            stream.write(f"[dim]No matches for {query!r}.[/dim]")
        else:
            stream.write(tbl)

    def _cmd_msg(self, args: list[str]) -> None:
        stream = self.query_one("#stream", RichLog)
        if not args:
            stream.write("[yellow]Usage:[/yellow] /msg <name_or_id>")
            return
        target = args[0]
        for ch_name, db in self._load_bench_dbs():
            try:
                res = db.inspect(message=target)
            except KeyError:
                continue
            msg = res.get("message") or res.get("frame") or {}
            id_hex = msg.get("can_id_hex") or msg.get("frame_id_hex") or ""
            tbl = Table(title=f"[{ch_name}] {msg.get('name')} ({id_hex}, len={msg.get('length')})", box=None, pad_edge=False)
            tbl.add_column("Signal", style="bold")
            tbl.add_column("Bits", style="cyan")
            tbl.add_column("Unit")
            tbl.add_column("Choices / Info", style="dim")
            for sig in msg.get("signals") or []:
                bits = f"{sig.get('start_bit', sig.get('bit_offset'))}|{sig.get('length', sig.get('width'))}"
                choices = str(sig["choices"]) if sig.get("choices") else ""
                tbl.add_row(str(sig["name"]), bits, str(sig.get("unit") or ""), choices)
            stream.write(tbl)
            return
        stream.write(f"[red]Message/frame {target!r} not found.[/red]")

    def _cmd_runs(self, _args: list[str]) -> None:
        stream = self.query_one("#stream", RichLog)
        runs = discover_runs(self.runs_dir)
        if not runs:
            stream.write(f"[dim]No runs found in {self.runs_dir}[/dim]")
            return
        tbl = Table(title=f"Recent Runs ({self.runs_dir})", box=None, pad_edge=False)
        tbl.add_column("Run ID", style="bold cyan")
        tbl.add_column("Bench")
        tbl.add_column("Result")
        tbl.add_column("Duration", style="dim")
        for run_id, _, s in runs[:15]:
            st = s.get("stats", {})
            failed = int(st.get("failed", 0)) + int(st.get("errors", 0))
            res_txt = Text(
                f"{st.get('passed', 0)}/{st.get('total', 0)} {'FAIL' if failed else 'PASS'}",
                style="bold red" if failed else "bold green",
            )
            tbl.add_row(run_id, str(s.get("bench", "-")), res_txt, f"{s.get('duration_s', 0)}s")
        stream.write(tbl)

    def _cmd_evidence(self, args: list[str]) -> None:
        stream = self.query_one("#stream", RichLog)
        runs = discover_runs(self.runs_dir)
        if not runs:
            stream.write(f"[dim]No runs found in {self.runs_dir}[/dim]")
            return
        run_id, run_dir, summary = runs[0]
        cases = summary.get("cases") or []

        if not args:
            tbl = Table(title=f"Run {run_id} Cases", box=None, pad_edge=False)
            tbl.add_column("Verdict", width=8)
            tbl.add_column("Case", style="bold")
            tbl.add_column("Duration", style="dim")
            tbl.add_column("Error")
            for c in cases:
                v = str(c.get("verdict", "none")).upper()
                style = "bold green" if v == "PASS" else ("bold red" if v in ("FAIL", "ERROR") else "yellow")
                tbl.add_row(Text(v, style=style), str(c.get("name")), f"{c.get('duration_ms', 0)} ms", str(c.get("error") or ""))
            stream.write(tbl)
            failed = [c for c in cases if c.get("evidence")]
            if failed:
                stream.write(f"[dim]Inspect failure bus slice with: /evidence {failed[0]['name']}[/dim]")
            return

        needle = args[0].lower()
        match = next(
            (c for c in cases if needle in str(c.get("name", "")).lower() or needle in str(c.get("nodeid", "")).lower()),
            None,
        )
        if match is None:
            stream.write(f"[red]No case matching {args[0]!r} in {run_id}[/red]")
            return
        if not match.get("evidence"):
            stream.write(f"[green]{match['nodeid']}[/green]: verdict={match['verdict']} (no failure evidence slice)")
            return

        ev_data = json.loads((run_dir / match["evidence"]).read_text(encoding="utf-8"))
        stream.write(f"[bold red][{ev_data['verdict'].upper()}][/bold red] [bold]{ev_data['nodeid']}[/bold]")
        if ev_data.get("error"):
            stream.write(f"[red]Error:[/red] {ev_data['error']}")
        for st in ev_data.get("steps") or []:
            tag = "[green]PASS[/green]" if st.get("status") == "pass" else "[red]FAIL[/red]"
            stream.write(f"  {tag} {st.get('name')} [dim]({st.get('duration_ms', 0)} ms)[/dim]")
            for ev in st.get("events") or []:
                stream.write(f"      [dim]{ev.get('rel_s', 0):.3f}s[/dim] [{ev.get('kind')}] {ev.get('summary')}")
        bus_slice = ev_data.get("bus_slice") or {}
        if bus_slice:
            bt = Table(title="Failure Bus Slice", box=None, pad_edge=False)
            bt.add_column("Ch", style="cyan")
            bt.add_column("Rel(s)", style="dim")
            bt.add_column("Dir", width=4)
            bt.add_column("ID", style="yellow")
            bt.add_column("Message", style="bold")
            bt.add_column("Decoded Signals / Data")
            for ch_name, frames in bus_slice.items():
                for f in frames[-30:]:
                    sigs = f.get("signals")
                    sig_str = ", ".join(f"{k}={v}" for k, v in sigs.items()) if isinstance(sigs, dict) and sigs else str(f.get("data", ""))
                    bt.add_row(ch_name, f"{f.get('rel_s', 0):.4f}", str(f.get("dir", "")).upper(), str(f.get("id", "")), str(f.get("message") or f.get("frame") or "-"), sig_str)
            stream.write(bt)

    def _cmd_report(self, args: list[str]) -> None:
        stream = self.query_one("#stream", RichLog)
        runs = discover_runs(self.runs_dir)
        if not runs:
            stream.write(f"[dim]No runs found in {self.runs_dir}[/dim]")
            return
        if args:
            target = next((r for r in runs if args[0] in r[0]), None)
            if target is None:
                stream.write(f"[red]Run matching {args[0]!r} not found.[/red]")
                return
        else:
            target = runs[0]
        report_path = target[1] / "report.html"
        if not report_path.is_file():
            stream.write(f"[red]report.html not found in {target[1]}[/red]")
            return
        webbrowser.open(report_path.as_uri())
        stream.write(f"[green]Opened[/green] {report_path}")

    def _cmd_run(self, args: list[str]) -> None:
        stream = self.query_one("#stream", RichLog)
        cmd = [sys.executable, "-m", "pytest", "--obt-runs-dir", str(self.runs_dir)]
        if self.bench_path and self.bench_path.is_file():
            cmd.extend(["--bench", str(self.bench_path)])
        cmd.extend(args)
        stream.write(f"[dim]$ {' '.join(cmd)}[/dim]")
        run_cwd = self.bench_path.parent if (not args and self.bench_path and self.bench_path.is_file()) else None
        proc = subprocess.run(cmd, capture_output=True, text=True, cwd=run_cwd)
        if proc.stdout:
            stream.write(proc.stdout.rstrip())
        if proc.stderr:
            stream.write(f"[red]{proc.stderr.rstrip()}[/red]")
        status = "[bold green]PASSED[/bold green]" if proc.returncode == 0 else f"[bold red]FAILED (exit {proc.returncode})[/bold red]"
        stream.write(f"Run finished: {status}")

    def _cmd_update(self, args: list[str]) -> None:
        stream = self.query_one("#stream", RichLog)

        class _SilentParser(argparse.ArgumentParser):
            def error(self, message: str) -> None:
                raise ValueError(message)

        parser = _SilentParser(prog="/update", add_help=False)
        parser.add_argument("--check", action="store_true")
        parser.add_argument("--force", action="store_true")
        parser.add_argument("--index-url", default=None)
        parser.add_argument("--version-url", default=None)
        ns = parser.parse_args(args)

        info = None
        if not (ns.force and not ns.check):
            try:
                info = check_for_update(version_url=ns.version_url, index_url=ns.index_url)
            except RuntimeError as exc:
                if not ns.force:
                    stream.write(f"[red]{exc}[/red]")
                    return
                stream.write(f"[yellow]Warning:[/yellow] {exc} (continuing with --force)")

        if ns.check:
            assert info is not None
            badge = "[bold yellow]Update available[/bold yellow]" if info.update_available else "[green]Up to date[/green]"
            stream.write(
                f"Current: [bold]v{info.current_version}[/bold]  •  "
                f"Latest: [bold]v{info.latest_version}[/bold]  ({badge})"
            )
            stream.write(f"[dim]Index: {info.index_url}[/dim]")
            if info.update_available:
                stream.write("[dim]Run /update to install the latest release.[/dim]")
            return

        if info is not None and not info.update_available and not ns.force:
            stream.write(
                f"[green]OpenBusTest is already up to date[/green] (v{info.current_version}). "
                f"[dim]Use /update --force to reinstall.[/dim]"
            )
            return

        target_index = resolve_index_url(ns.index_url or (info.index_url if info else None))
        if info is not None:
            stream.write(f"Updating [bold]v{info.current_version}[/bold] -> [bold green]v{info.latest_version}[/bold green] ...")
        else:
            stream.write(f"Reinstalling OpenBusTest from [dim]{target_index}[/dim] ...")

        res = perform_update(index_url=target_index)
        if res.detached:
            stream.write(f"[yellow]{res.message}[/yellow]")
            self.exit()
            return
        if res.stdout:
            stream.write(res.stdout.rstrip())
        if res.stderr:
            stream.write(f"[red]{res.stderr.rstrip()}[/red]")
        if res.updated:
            stream.write("[bold green]Updated successfully![/bold green] [dim]Restart `obt tui` to use the new version.[/dim]")
        else:
            stream.write(f"[bold red]{res.message}[/bold red]")

    def _cmd_probe(self, args: list[str]) -> None:
        stream = self.query_one("#stream", RichLog)
        if len(args) < 2:
            stream.write("[yellow]Usage:[/yellow] /probe <ecu> <hex_pdu>")
            return
        if not self.bench_path or not self.bench_path.is_file():
            stream.write("[red]No bench.yaml loaded. Use /bench <path> first.[/red]")
            return
        ecu_name = args[0]
        pdu = " ".join(args[1:])
        with Bench.from_file(self.bench_path) as bench:
            resp = bench.uds(ecu_name).request(pdu)
            style = "green" if resp.ok else "red"
            stream.write(
                f"[{style}]{ecu_name}[/{style}] [{resp.request_hex}] -> [{resp.hex or resp.outcome}] "
                f"({resp.elapsed_ms:.1f} ms)"
            )


def launch_tui(*, runs_dir: str | Path = "runs", bench_path: str | Path | None = None) -> int:
    app = OpenBusTestTUI(runs_dir=runs_dir, bench_path=bench_path)
    app.run()
    return 0

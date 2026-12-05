"""Tests for OpenBusTest project scaffolding (`obt new` / `scaffold_project`)."""

from __future__ import annotations

from pathlib import Path

import pytest

from openbustest.cli import main as cli_main
from openbustest.runtime.bench import BenchConfig
from openbustest.scaffold import ScaffoldOptions, scaffold_project


def test_scaffold_canfd_default_and_parseable(tmp_path: Path) -> None:
    project_dir = tmp_path / "bcm_test"
    res = scaffold_project(ScaffoldOptions(target_dir=project_dir, backend="toomoss", ecu="bcm"))

    assert res.root == project_dir.resolve()
    assert res.bench_path == (project_dir / "bench.yaml").resolve()
    assert (project_dir / "db").is_dir()
    assert {p.name for p in res.created} == {"bench.yaml", "test_smoke.py", "AGENTS.md", ".gitignore"}
    assert res.skipped == []

    cfg = BenchConfig.from_file(res.bench_path)
    assert cfg.name == "bcm_test"
    assert cfg.hardware.backend == "toomoss"
    assert "main_can" in cfg.can_channels
    assert cfg.can_channels["main_can"].is_fd is True
    assert cfg.can_channels["main_can"].brs is True
    assert cfg.ecus["bcm"].physical_id == 0x7E0
    assert cfg.ecus["bcm"].response_id == 0x7E8


def test_scaffold_lin_and_auto_discover_ldf(tmp_path: Path) -> None:
    project_dir = tmp_path / "door_lin_suite"
    (project_dir / "db").mkdir(parents=True)
    (project_dir / "db" / "door.ldf").write_text("LIN_description_file;", encoding="utf-8")

    res = scaffold_project(
        ScaffoldOptions(target_dir=project_dir, backend="vector", bus="lin", ecu="door", nad=0x12)
    )
    cfg = BenchConfig.from_file(res.bench_path)
    assert cfg.hardware.backend == "vector"
    assert "main_lin" in cfg.lin_channels
    assert cfg.lin_channels["main_lin"].ldf == str((project_dir / "db" / "door.ldf").resolve())
    assert cfg.ecus["door"].protocol == "lin"
    assert cfg.ecus["door"].nad == 0x12


def test_scaffold_auto_discover_dbc_and_skip_without_force(tmp_path: Path) -> None:
    project_dir = tmp_path / "vcu"
    project_dir.mkdir()
    (project_dir / "vehicle.dbc").write_text("VERSION \"\"\n", encoding="utf-8")

    first = scaffold_project(ScaffoldOptions(target_dir=project_dir, bus="can"))
    cfg = BenchConfig.from_file(first.bench_path)
    assert cfg.can_channels["main_can"].is_fd is False
    assert cfg.can_channels["main_can"].dbc == str((project_dir / "vehicle.dbc").resolve())

    # Second run without force preserves existing files
    (project_dir / "test_smoke.py").write_text("# custom test\n", encoding="utf-8")
    second = scaffold_project(ScaffoldOptions(target_dir=project_dir, bus="can"))
    assert second.created == []
    assert len(second.skipped) == 4
    assert (project_dir / "test_smoke.py").read_text(encoding="utf-8") == "# custom test\n"

    # With force=True, files are regenerated
    third = scaffold_project(ScaffoldOptions(target_dir=project_dir, bus="can", force=True))
    assert len(third.created) == 4
    assert "def test_read_vin" in (project_dir / "test_smoke.py").read_text(encoding="utf-8")


def test_scaffold_invalid_options_raise(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="Unsupported backend"):
        scaffold_project(ScaffoldOptions(target_dir=tmp_path / "a", backend="invalid"))
    with pytest.raises(ValueError, match="Unsupported bus"):
        scaffold_project(ScaffoldOptions(target_dir=tmp_path / "b", bus="flexray"))


def test_cli_new_and_interactive(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    out_dir = tmp_path / "cli_ecu"
    rc = cli_main([
        "new",
        str(out_dir),
        "--backend", "pcan",
        "--bus", "canfd",
        "--ecu", "bms",
        "--req-id", "0x720",
        "--resp-id", "0x728",
    ])
    assert rc == 0
    cfg = BenchConfig.from_file(out_dir / "bench.yaml")
    assert cfg.hardware.backend == "pcan"
    assert cfg.ecus["bms"].physical_id == 0x720
    assert cfg.ecus["bms"].response_id == 0x728

    # Interactive mode
    interactive_dir = tmp_path / "interactive_ecu"
    answers = iter(["toomoss", "lin", "mirror", "0x05"])
    monkeypatch.setattr("builtins.input", lambda _prompt: next(answers))
    rc2 = cli_main(["new", str(interactive_dir), "-i"])
    assert rc2 == 0
    cfg2 = BenchConfig.from_file(interactive_dir / "bench.yaml")
    assert cfg2.hardware.backend == "toomoss"
    assert cfg2.ecus["mirror"].protocol == "lin"
    assert cfg2.ecus["mirror"].nad == 0x05


def test_bundled_preset_rs_dll_in_search_paths(monkeypatch: pytest.MonkeyPatch) -> None:
    from openbustest.driver import preset_rs as pr

    monkeypatch.delenv("PRESET_RS_DLL", raising=False)
    monkeypatch.setattr(pr, "_lib_name", lambda: "preset_rs.dll")
    paths = pr._candidate_paths()
    bin_dir = (Path(pr.__file__).resolve().parent / "bin").resolve()
    expected = bin_dir / "preset_rs.dll"
    assert any(Path(p).resolve() == expected for p in paths if Path(p).is_absolute())
    for dll_name in ("preset_rs.dll", "USB2XXX.dll", "libusb-1.0.dll"):
        assert (bin_dir / dll_name).is_file()

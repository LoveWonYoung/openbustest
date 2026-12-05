"""CANoe-style HTML test report generator for bus-mcp.

Generates standalone, printable, collapsible HTML test reports matching the
Vector CANoe test report visual layout and CSS conventions, using only the
Python standard library.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from html import escape
from pathlib import Path
from typing import Iterable


class Verdict(str, Enum):
    """Standard test verdict levels matching CANoe report styling."""

    PASS = "pass"
    FAIL = "fail"
    ERROR = "error"
    INCONCLUSIVE = "inconclusive"
    WARNING = "warning"
    NONE = "none"
    NOT_EXECUTED = "not_executed"

    @classmethod
    def coerce(cls, value: Verdict | str) -> Verdict:
        if isinstance(value, cls):
            return value
        normalized = str(value).strip().lower().replace(" ", "_")
        aliases = {
            "passed": cls.PASS,
            "ok": cls.PASS,
            "failed": cls.FAIL,
            "err": cls.ERROR,
            "warn": cls.WARNING,
            "not_run": cls.NOT_EXECUTED,
            "skipped": cls.NOT_EXECUTED,
            "-": cls.NONE,
            "": cls.NONE,
        }
        if normalized in aliases:
            return aliases[normalized]
        return cls(normalized)


_OVERALL_BANNER: dict[Verdict, tuple[str, str]] = {
    Verdict.PASS: ("PositiveResult", "Test passed"),
    Verdict.FAIL: ("NegativeResult", "Test failed"),
    Verdict.ERROR: ("ErrorResult", "Test error"),
    Verdict.INCONCLUSIVE: ("InconclusiveResult", "Test inconclusive"),
    Verdict.WARNING: ("InconclusiveResult", "Test warning"),
    Verdict.NONE: ("NoneResult", "No test result"),
    Verdict.NOT_EXECUTED: ("NoneResult", "Not executed"),
}

_CASE_HEADING_CLASS: dict[Verdict, str] = {
    Verdict.PASS: "TestcaseHeadingPositiveResult",
    Verdict.FAIL: "TestcaseHeadingNegativeResult",
    Verdict.ERROR: "TestcaseHeadingErrorResult",
    Verdict.INCONCLUSIVE: "TestcaseHeadingInconclusiveResult",
    Verdict.WARNING: "TestcaseHeadingInconclusiveResult",
    Verdict.NONE: "TestcaseHeadingNoneResult",
    Verdict.NOT_EXECUTED: "TestcaseHeadingDefaultResult",
}

_CASE_HEADING_TEXT: dict[Verdict, str] = {
    Verdict.PASS: "Passed",
    Verdict.FAIL: "Failed",
    Verdict.ERROR: "Error",
    Verdict.INCONCLUSIVE: "Inconclusive",
    Verdict.WARNING: "Warning",
    Verdict.NONE: "None",
    Verdict.NOT_EXECUTED: "Not executed",
}

_RESULT_CELL_CLASS: dict[Verdict, str] = {
    Verdict.PASS: "PositiveResultCell",
    Verdict.FAIL: "NegativeResultCell",
    Verdict.ERROR: "ErrorResultCell",
    Verdict.INCONCLUSIVE: "InconclusiveResultCell",
    Verdict.WARNING: "WarningCell",
    Verdict.NONE: "NoneResultCell",
    Verdict.NOT_EXECUTED: "DefaultCell",
}

_RESULT_CELL_TEXT: dict[Verdict, str] = {
    Verdict.PASS: "pass",
    Verdict.FAIL: "fail",
    Verdict.ERROR: "error",
    Verdict.INCONCLUSIVE: "inconclusive",
    Verdict.WARNING: "warning",
    Verdict.NONE: "none",
    Verdict.NOT_EXECUTED: "not executed",
}

_BLOCK_BG_CLASS: dict[Verdict, str] = {
    Verdict.PASS: "PositiveResultBackground",
    Verdict.FAIL: "NegativeResultBackground",
    Verdict.ERROR: "ErrorResultBackground",
    Verdict.INCONCLUSIVE: "InconclusiveResultBackground",
    Verdict.WARNING: "WarningResultBackground",
    Verdict.NONE: "NoneResultBackground",
    Verdict.NOT_EXECUTED: "DefaultTableBackground",
}


REPORT_CSS = """\
@media screen {
  body {
    background-color: rgb(255, 255, 255);
    font-family: arial, verdana, trebuchet, officina, sans-serif;
  }
}

@media print {
  body {
    background-color: rgb(255, 255, 255);
    font-family: arial, verdana, trebuchet, officina, sans-serif;
  }

  a {
    text-decoration: none;
  }

  .HeadingTable, .SubHeadingTable, .GroupHeadingTable, .GroupEndTable {
    border-width: 2px;
    border-style: solid;
    border-color: rgb(150, 150, 150);
  }

  .ResultBlockHeading {
    border-width: 1px;
    border-style: solid;
    border-color: rgb(150, 150, 150);
  }

  table.ResultTable, table.OverviewTable, table.CheckStatisticsTable {
    border-collapse: collapse;
  }

  td.DefaultCell, td.DefineCell, td.NumberCell, td.NumberCellPositiveResult, td.NumberCellNegativeResult,
  td.NumberCellErrorResult, td.NumberCellInconclusiveResult, td.NumberCellNoneResult, td.NumberCellNoColor,
  td.PositiveResultCell, td.NegativeResultCell, td.WarningCell, td.NoneResultCell, td.InconclusiveResultCell,
  td.ErrorResultCell, th.TableHeadingCell {
    border-width: 1px;
    border-style: solid;
    border-color: rgb(150, 150, 150);
  }

  .PatternSeparator {
    border-style: none;
  }

  .PositiveResult, .NegativeResult, .NoneResult, .InconclusiveResult, .ErrorResult,
  .TestcaseHeadingDefaultResult, .TestcaseHeadingPositiveResult, .TestcaseHeadingNegativeResult {
    border-bottom: 2px solid;
  }

  table.ScreenOnly, a.Undecorated, .LinkCell {
    display: none;
  }
}

a.Undecorated {
  text-decoration: none;
}
a.Undecorated:hover {
  color: red;
}
.NavStyle {
  background-color: rgb(220, 221, 222);
}
td.LinkCell, td.UpCell {
  width: 1px;
  white-space: nowrap;
}

table {
  margin-bottom: 10px;
  vertical-align: top;
  border: 0;
  border-spacing: 1px;
  padding: 2px;
}
table.ScreenOnly {
  vertical-align: top;
  margin-bottom: 10px;
}
.NoMarginBottom {
  margin-bottom: 0px;
}
.HeadingTable {
  width: 100%;
  text-align: center;
  margin-top: 15px;
  margin-bottom: 30px;
  margin-left: auto;
  margin-right: auto;
  background-color: rgb(220, 221, 222);
}
.SubHeadingTable {
  width: 100%;
  text-align: center;
  margin-top: 15px;
  margin-bottom: 25px;
  background-color: rgb(220, 221, 222);
}
.GroupHeadingTable, .GroupEndTable {
  width: 100%;
  text-align: center;
  margin-top: 15px;
  padding-right: 20px;
  background-color: rgb(220, 221, 222);
}
.DefaultTable {
  padding: 0px;
  border-spacing: 0px;
}
.CheckStatisticsTable {
  margin-bottom: 8px;
  padding-right: 20px;
}
.OverviewTable {
  text-align: left;
}
.OverviewResultTable {
  width: 100%;
  margin-bottom: 0px;
  border-spacing: 0px;
  padding: 0px;
  text-align: center;
}
.ResultTable {
  width: 100%;
  text-align: left;
  padding-right: 20px;
}
.ResultTableInner {
  width: 100%;
  text-align: left;
  padding-right: 0px;
}
table.ResultTable td, table.ChildLinkTable td {
  vertical-align: top;
}
.ChildLinkTable {
  width: 1px;
  text-align: left;
}
.InfoTable {
  text-align: left;
  padding-right: 0px;
  margin-bottom: 0px;
  border-spacing: 0px;
}
.InfoTableExpand {
  width: 100%;
  text-align: left;
  padding-right: 0px;
  margin-bottom: 0px;
  border-spacing: 0px;
}
.OverallResultTable {
  width: 50%;
  text-align: center;
  margin-bottom: 20px;
  margin-left: auto;
  margin-right: auto;
  font-weight: bold;
}

.TableHeadingCell {
  background-color: rgb(179, 179, 179);
  font-family: arial, verdana, trebuchet, officina, sans-serif;
  font-weight: bold;
  text-align: center;
}
.CellNoColor {
  text-align: left;
  vertical-align: top;
}
.DefineCell {
  background-color: rgb(179, 179, 179);
  text-align: left;
}
.DefaultCell, .DefaultCellBold {
  background-color: rgb(229, 229, 229);
  text-align: left;
}
.DefaultCellBold {
  font-weight: bold;
}
.NumberCell {
  background-color: rgb(229, 229, 229);
  text-align: center;
  min-width: 50px;
}
.NumberCellNegativeResult {
  background-color: rgb(240, 0, 0);
  text-align: center;
  min-width: 50px;
}
.NumberCellPositiveResult {
  background-color: rgb(25, 165, 88);
  text-align: center;
  min-width: 50px;
}
.NumberCellNoneResult {
  background-color: rgb(105, 105, 105);
  text-align: center;
  min-width: 50px;
}
.NumberCellInconclusiveResult {
  background-color: rgb(255, 165, 0);
  text-align: center;
  min-width: 50px;
}
.NumberCellErrorResult {
  background-color: rgb(205, 0, 0);
  text-align: center;
  min-width: 50px;
}
.NumberCellNoColor {
  text-align: center;
}

.PositiveResultCell { background-color: rgb(25, 165, 88); }
.NegativeResultCell { background-color: rgb(240, 0, 0); }
.NoneResultCell { background-color: rgb(105, 105, 105); }
.InconclusiveResultCell { background-color: rgb(255, 165, 0); }
.ErrorResultCell { background-color: rgb(205, 0, 0); white-space: nowrap; }
.WarningCell { background-color: rgb(255, 255, 0); }

.TestcaseHeadingDefaultResult { background-color: rgb(179, 179, 179); }
.TestcaseHeadingPositiveResult { background-color: rgb(25, 165, 88); }
.TestcaseHeadingNegativeResult { background-color: rgb(240, 0, 0); }
.TestcaseHeadingNoneResult { background-color: rgb(105, 105, 105); }
.TestcaseHeadingInconclusiveResult { background-color: rgb(255, 165, 0); }
.TestcaseHeadingErrorResult { background-color: rgb(205, 0, 0); }

.PatternSeparator {
  height: 0.2em;
}

.NegativeResult {
  background-color: rgb(240, 0, 0);
  text-align: center;
  font-weight: bold;
}
.PositiveResult {
  background-color: rgb(25, 165, 88);
  text-align: center;
  font-weight: bold;
}
.NoneResult {
  background-color: rgb(105, 105, 105);
  text-align: center;
  font-weight: bold;
}
.InconclusiveResult {
  background-color: rgb(255, 165, 0);
  text-align: center;
  font-weight: bold;
}
.ErrorResult {
  background-color: rgb(205, 0, 0);
  text-align: center;
  font-weight: bold;
}

.Heading1 {
  font-family: arial, sans-serif;
  font-weight: bold;
  font-size: 26px;
}
.Heading2 {
  font-family: arial, sans-serif;
  font-weight: bold;
  font-size: 20px;
}
.Heading3 {
  font-family: arial, sans-serif;
  font-weight: bold;
  font-size: 18px;
  margin-bottom: 20px;
  margin-top: 20px;
}
.Heading4 {
  font-family: arial, sans-serif;
  font-weight: bold;
  font-size: 16px;
  margin-top: 10px;
  margin-bottom: 10px;
}

img {
  margin-bottom: 10px;
  margin-right: 10px;
}
p {
  margin-bottom: 20px;
}

.DefaultTableBackground {
  background-color: rgb(229, 229, 229);
  border-spacing: 0px;
  padding: 0px;
}
.NegativeResultBackground {
  background-color: rgb(240, 0, 0);
  border-spacing: 0px;
  padding: 0px;
}
.PositiveResultBackground {
  background-color: rgb(25, 165, 88);
  border-spacing: 0px;
  padding: 0px;
}
.WarningResultBackground {
  background-color: rgb(255, 255, 0);
  border-spacing: 0px;
  padding: 0px;
}
.NoneResultBackground {
  background-color: rgb(105, 105, 105);
  border-spacing: 0px;
  padding: 0px;
}
.InconclusiveResultBackground {
  background-color: rgb(255, 165, 0);
  border-spacing: 0px;
  padding: 0px;
}
.ErrorResultBackground {
  background-color: rgb(205, 0, 0);
  border-spacing: 0px;
  padding: 0px;
}
.TestGroupHeadingBackground {
  background-color: rgb(179, 179, 179);
}
.Indentation {
  margin-left: 20px;
}
"""


REPORT_JS = """\
(function () {
  var EXPANDED = '[\\u2212]';
  var COLLAPSED = '[+]';

  function matchesHierarchy(fullId, prefix) {
    if (prefix === '') {
      return true;
    }
    return fullId === prefix || fullId.indexOf(prefix + '.') === 0;
  }

  window.toggleSection = function (id, linkEl) {
    var current = linkEl ? linkEl.textContent : EXPANDED;
    var nextText = current === COLLAPSED ? EXPANDED : COLLAPSED;
    var nextDisplay = nextText === COLLAPSED ? 'none' : '';

    var links = document.querySelectorAll('a[id^="lnk_"]');
    for (var i = 0; i < links.length; i++) {
      var suffix = links[i].id.slice(4);
      if (matchesHierarchy(suffix, id)) {
        links[i].textContent = nextText;
      }
    }

    var divs = document.querySelectorAll('div[id^="div_"]');
    for (var j = 0; j < divs.length; j++) {
      var divSuffix = divs[j].id.slice(4);
      if (matchesHierarchy(divSuffix, id)) {
        divs[j].style.display = nextDisplay;
      }
    }
  };
})();
"""


def _fmt_ts(value: float | str | None) -> str:
    if value is None:
        return ""
    if isinstance(value, (int, float)):
        return f"{value:10.6f}"
    return str(value)


def _fmt_time(value: datetime | str | None) -> str:
    if value is None:
        return ""
    if isinstance(value, datetime):
        return value.strftime("%Y-%m-%d %H:%M:%S")
    return str(value)


def _esc(text: object) -> str:
    return escape(str(text), quote=True)


@dataclass
class HardwareInterface:
    """One row in a Hardware interface table (CAN, LIN, I/O, etc.)."""

    channel: str
    device: str
    serial_number: str = "-"
    driver_dll_version: str = "-"
    driver_version: str = "-"


@dataclass
class HardwareSection:
    """Named hardware table under General Test Information -> Hardware."""

    title: str
    interfaces: list[HardwareInterface] = field(default_factory=list)


@dataclass
class LogRecording:
    """One row in the Logging and video recordings table."""

    start_time: float | str
    end_time: float | str
    file_path: str


@dataclass
class StepEntry:
    """One row in a Test Case or Preparation/Completion ResultTable."""

    timestamp: float | str
    step_type: str
    description: str
    result: str = "-"
    verdict: Verdict | None = None

    def resolved_cell_class(self) -> str:
        if self.verdict is not None:
            return _RESULT_CELL_CLASS.get(self.verdict, "DefaultCell")
        lowered = self.result.strip().lower()
        if lowered in ("pass", "passed"):
            return "PositiveResultCell"
        if lowered in ("fail", "failed"):
            return "NegativeResultCell"
        if lowered == "error":
            return "ErrorResultCell"
        if lowered == "warning":
            return "WarningCell"
        if lowered == "inconclusive":
            return "InconclusiveResultCell"
        return "DefaultCell"


@dataclass
class ResultBlock:
    """Titled result block inside Preparation/Completion (e.g. PreCondition)."""

    title: str
    verdict: Verdict = Verdict.PASS
    steps: list[StepEntry] = field(default_factory=list)


@dataclass
class CheckStatistic:
    """One Check Statistics block inside a Test Case."""

    name: str
    check_id: str = ""
    verdict: Verdict = Verdict.PASS
    parameters: dict[str, str] = field(default_factory=dict)
    statistics: dict[str, str] = field(default_factory=dict)


@dataclass
class ModulePhase:
    """Preparation or Completion section of Test Module Information."""

    title: str
    begin_label: str
    end_label: str
    begin_time: datetime | str = ""
    end_time: datetime | str = ""
    begin_timestamp: float | None = None
    end_timestamp: float | None = None
    blocks: list[ResultBlock] = field(default_factory=list)


@dataclass
class TestCase:
    """Single test case with optional steps and check statistics."""

    __test__ = False

    name: str
    tc_id: str = ""
    description: str = ""
    verdict: Verdict = Verdict.NOT_EXECUTED
    begin_time: datetime | str = ""
    end_time: datetime | str = ""
    begin_timestamp: float | None = None
    end_timestamp: float | None = None
    check_statistics: list[CheckStatistic] = field(default_factory=list)
    steps: list[StepEntry] = field(default_factory=list)

    def add_step(
        self,
        description: str,
        *,
        step_type: str = "STEP",
        result: str = "-",
        timestamp: float | str = 0.0,
        verdict: Verdict | str | None = None,
    ) -> StepEntry:
        resolved_verdict = Verdict.coerce(verdict) if verdict is not None else None
        entry = StepEntry(
            timestamp=timestamp,
            step_type=step_type,
            description=description,
            result=result,
            verdict=resolved_verdict,
        )
        self.steps.append(entry)
        return entry

    def info(self, description: str, *, timestamp: float | str = 0.0) -> StepEntry:
        return self.add_step(description, step_type="INFO", result="-", timestamp=timestamp)

    def pass_step(self, description: str, *, timestamp: float | str = 0.0) -> StepEntry:
        if self.verdict == Verdict.NOT_EXECUTED:
            self.verdict = Verdict.PASS
        return self.add_step(
            description,
            step_type="Pass",
            result="pass",
            timestamp=timestamp,
            verdict=Verdict.PASS,
        )

    def fail_step(self, description: str, *, timestamp: float | str = 0.0) -> StepEntry:
        self.verdict = Verdict.FAIL
        return self.add_step(
            description,
            step_type="Fail",
            result="fail",
            timestamp=timestamp,
            verdict=Verdict.FAIL,
        )

    def warn_step(self, description: str, *, timestamp: float | str = 0.0) -> StepEntry:
        return self.add_step(
            description,
            step_type="Warning",
            result="warning",
            timestamp=timestamp,
            verdict=Verdict.WARNING,
        )

    def add_check_statistic(
        self,
        name: str,
        *,
        verdict: Verdict | str = Verdict.PASS,
        parameters: dict[str, str] | None = None,
        statistics: dict[str, str] | None = None,
        check_id: str = "",
    ) -> CheckStatistic:
        stat = CheckStatistic(
            name=name,
            check_id=check_id,
            verdict=Verdict.coerce(verdict),
            parameters=dict(parameters or {}),
            statistics=dict(statistics or {}),
        )
        self.check_statistics.append(stat)
        return stat

    @property
    def is_executed(self) -> bool:
        return self.verdict != Verdict.NOT_EXECUTED


@dataclass
class TestGroup:
    """Hierarchical test group containing child groups and/or test cases."""

    __test__ = False

    name: str
    items: list[TestGroup | TestCase] = field(default_factory=list)

    def add_group(self, name: str) -> TestGroup:
        group = TestGroup(name=name)
        self.items.append(group)
        return group

    def add_case(
        self,
        name: str,
        *,
        tc_id: str = "",
        description: str = "",
        verdict: Verdict | str = Verdict.NOT_EXECUTED,
        begin_time: datetime | str = "",
        end_time: datetime | str = "",
        begin_timestamp: float | None = None,
        end_timestamp: float | None = None,
    ) -> TestCase:
        case = TestCase(
            name=name,
            tc_id=tc_id,
            description=description,
            verdict=Verdict.coerce(verdict),
            begin_time=begin_time,
            end_time=end_time,
            begin_timestamp=begin_timestamp,
            end_timestamp=end_timestamp,
        )
        self.items.append(case)
        return case

    def iter_cases(self) -> Iterable[TestCase]:
        for item in self.items:
            if isinstance(item, TestCase):
                yield item
            else:
                yield from item.iter_cases()

    @property
    def has_executed_cases(self) -> bool:
        return any(case.is_executed for case in self.iter_cases())


@dataclass
class TestReport:
    """Root container and renderer for a CANoe-style HTML test report."""

    __test__ = False

    title: str
    begin_time: datetime | str = ""
    end_time: datetime | str = ""
    begin_timestamp: float | None = None
    end_timestamp: float | None = None
    overall_verdict: Verdict | None = None
    hardware_sections: list[HardwareSection] = field(default_factory=list)
    log_recordings: list[LogRecording] = field(default_factory=list)
    preparation: ModulePhase | None = None
    completion: ModulePhase | None = None
    groups: list[TestGroup] = field(default_factory=list)

    def add_group(self, name: str) -> TestGroup:
        group = TestGroup(name=name)
        self.groups.append(group)
        return group

    def add_hardware_section(
        self,
        title: str,
        interfaces: list[HardwareInterface] | None = None,
    ) -> HardwareSection:
        section = HardwareSection(title=title, interfaces=list(interfaces or []))
        self.hardware_sections.append(section)
        return section

    def add_log_recording(
        self,
        start_time: float | str,
        end_time: float | str,
        file_path: str,
    ) -> LogRecording:
        rec = LogRecording(start_time=start_time, end_time=end_time, file_path=file_path)
        self.log_recordings.append(rec)
        return rec

    def set_preparation(
        self,
        *,
        begin_time: datetime | str = "",
        end_time: datetime | str = "",
        begin_timestamp: float | None = None,
        end_timestamp: float | None = None,
        blocks: list[ResultBlock] | None = None,
    ) -> ModulePhase:
        self.preparation = ModulePhase(
            title="Preparation of Test Module",
            begin_label="Preparation begin: ",
            end_label="Preparation end: ",
            begin_time=begin_time,
            end_time=end_time,
            begin_timestamp=begin_timestamp,
            end_timestamp=end_timestamp,
            blocks=list(blocks or []),
        )
        return self.preparation

    def set_completion(
        self,
        *,
        begin_time: datetime | str = "",
        end_time: datetime | str = "",
        begin_timestamp: float | None = None,
        end_timestamp: float | None = None,
        blocks: list[ResultBlock] | None = None,
    ) -> ModulePhase:
        self.completion = ModulePhase(
            title="Completion of Test Module",
            begin_label="Completion begin: ",
            end_label="Completion end: ",
            begin_time=begin_time,
            end_time=end_time,
            begin_timestamp=begin_timestamp,
            end_timestamp=end_timestamp,
            blocks=list(blocks or []),
        )
        return self.completion

    def iter_cases(self) -> Iterable[TestCase]:
        for group in self.groups:
            yield from group.iter_cases()

    def compute_statistics(self) -> dict[str, int]:
        cases = list(self.iter_cases())
        total = len(cases)
        executed = sum(1 for c in cases if c.is_executed)
        not_executed = total - executed
        passed = sum(1 for c in cases if c.verdict == Verdict.PASS)
        failed = sum(1 for c in cases if c.verdict == Verdict.FAIL)
        errors = sum(1 for c in cases if c.verdict == Verdict.ERROR)
        inconclusive = sum(1 for c in cases if c.verdict == Verdict.INCONCLUSIVE)
        return {
            "total": total,
            "executed": executed,
            "not_executed": not_executed,
            "passed": passed,
            "failed": failed,
            "errors": errors,
            "inconclusive": inconclusive,
        }

    def resolved_overall_verdict(self) -> Verdict:
        if self.overall_verdict is not None:
            return Verdict.coerce(self.overall_verdict)
        executed = [c.verdict for c in self.iter_cases() if c.is_executed]
        if not executed:
            return Verdict.NONE
        if Verdict.ERROR in executed:
            return Verdict.ERROR
        if Verdict.FAIL in executed:
            return Verdict.FAIL
        if Verdict.INCONCLUSIVE in executed:
            return Verdict.INCONCLUSIVE
        if Verdict.WARNING in executed:
            return Verdict.WARNING
        if Verdict.PASS in executed:
            return Verdict.PASS
        return Verdict.NONE

    def render_html(self) -> str:
        verdict = self.resolved_overall_verdict()
        banner_class, banner_text = _OVERALL_BANNER[verdict]

        parts: list[str] = [
            "<!DOCTYPE html>",
            "<html>",
            "  <head>",
            '    <meta charset="UTF-8">',
            f"    <title>{_esc(self.title)}</title>",
            '    <style type="text/css">',
            REPORT_CSS,
            "    </style>",
            '    <script type="text/javascript">',
            REPORT_JS,
            "    </script>",
            "  </head>",
            "  <body>",
            '    <a name="TOP"></a>',
            '    <table class="HeadingTable">',
            "      <tr>",
            f'        <td><big class="Heading1">Report: {_esc(self.title)}</big></td>',
            "      </tr>",
            "    </table>",
            '    <table class="OverallResultTable">',
            "      <tr>",
            f'        <td class="{banner_class}">{_esc(banner_text)}</td>',
            "      </tr>",
            "    </table>",
        ]

        if self.hardware_sections or self.log_recordings:
            parts.extend(self._render_general_info())

        parts.extend(self._render_overview())

        if self.preparation or self.completion:
            parts.extend(self._render_module_info())

        parts.extend(self._render_details())

        parts.extend(
            [
                '    <table class="SubHeadingTable">',
                "      <tr>",
                '        <td><div class="Heading2">End of Report</div></td>',
                "      </tr>",
                "    </table>",
                "  </body>",
                "</html>",
                "",
            ]
        )
        return "\n".join(parts)

    def save(self, path: str | Path) -> Path:
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(self.render_html(), encoding="utf-8")
        return target

    # ---- internal renderers ----

    def _render_general_info(self) -> list[str]:
        out = [
            '    <a name="GeneralTestInfo"></a>',
            '    <table class="SubHeadingTable">',
            "      <tr>",
            '        <td><div class="Heading2">General Test Information</div></td>',
            "      </tr>",
            "    </table>",
            '    <div class="Indentation">',
        ]
        if self.hardware_sections:
            out.append('      <div class="Heading4">Hardware</div>')
            for section in self.hardware_sections:
                out.append('      <div class="Indentation">')
                out.append(f'        <div class="Heading4">{_esc(section.title)}</div>')
                out.append('        <div class="Indentation">')
                out.append("          <table>")
                out.append("            <tr>")
                out.append('              <th class="TableHeadingCell">Channel</th>')
                out.append('              <th class="TableHeadingCell">Device</th>')
                out.append('              <th class="TableHeadingCell">Serial number</th>')
                out.append('              <th class="TableHeadingCell">Driver DLL version</th>')
                out.append('              <th class="TableHeadingCell">Driver version</th>')
                out.append("            </tr>")
                for iface in section.interfaces:
                    out.append("            <tr>")
                    out.append(f'              <td class="NumberCell">{_esc(iface.channel)}</td>')
                    out.append(f'              <td class="NumberCell">{_esc(iface.device)}</td>')
                    out.append(f'              <td class="NumberCell">{_esc(iface.serial_number)}</td>')
                    out.append(f'              <td class="NumberCell">{_esc(iface.driver_dll_version)}</td>')
                    out.append(f'              <td class="NumberCell">{_esc(iface.driver_version)}</td>')
                    out.append("            </tr>")
                out.append("          </table>")
                out.append("        </div>")
                out.append("      </div>")

        if self.log_recordings:
            out.append('      <div class="Heading4">Logging and video recordings</div>')
            out.append('      <div class="Indentation">')
            out.append("        <table>")
            out.append("          <tr>")
            out.append('            <th class="TableHeadingCell">Start Time</th>')
            out.append('            <th class="TableHeadingCell">End Time</th>')
            out.append('            <th class="TableHeadingCell">Logging/Video File</th>')
            out.append("          </tr>")
            for rec in self.log_recordings:
                out.append("          <tr>")
                out.append(f'            <td class="NumberCell">{_esc(_fmt_ts(rec.start_time))}</td>')
                out.append(f'            <td class="NumberCell">{_esc(_fmt_ts(rec.end_time))}</td>')
                out.append(
                    f'            <td class="NumberCell" style="text-align:left">{_esc(rec.file_path)}</td>'
                )
                out.append("          </tr>")
            out.append("        </table>")
            out.append("      </div>")

        out.append("    </div>")
        return out

    def _render_time_table(
        self,
        begin_label: str,
        end_label: str,
        begin_time: datetime | str,
        end_time: datetime | str,
        begin_ts: float | None,
        end_ts: float | None,
    ) -> list[str]:
        b_time = _fmt_time(begin_time)
        e_time = _fmt_time(end_time)
        if not (b_time or e_time or begin_ts is not None or end_ts is not None):
            return []
        b_ts_str = f"(logging timestamp {_fmt_ts(begin_ts)})" if begin_ts is not None else ""
        e_ts_str = f"(logging timestamp {_fmt_ts(end_ts)})" if end_ts is not None else ""
        return [
            '      <table class="DefaultTable">',
            "        <tr>",
            f'          <td style="padding-right: 0.5em;" class="CellNoColor">{_esc(begin_label)}</td>',
            f'          <td style="padding-right: 0.5em;" class="CellNoColor">{_esc(b_time)}</td>',
            f'          <td class="CellNoColor">{_esc(b_ts_str)}</td>',
            "        </tr>",
            "        <tr>",
            f'          <td style="padding-right: 0.5em;" class="CellNoColor">{_esc(end_label)}</td>',
            f'          <td style="padding-right: 0.5em;" class="CellNoColor">{_esc(e_time)}</td>',
            f'          <td class="CellNoColor" style="white-space: nowrap;">{_esc(e_ts_str)}</td>',
            "        </tr>",
            "      </table>",
        ]

    def _render_overview(self) -> list[str]:
        stats = self.compute_statistics()
        total = stats["total"]
        executed = stats["executed"]
        not_executed = stats["not_executed"]
        passed = stats["passed"]
        failed = stats["failed"]
        errors = stats["errors"]
        inconclusive = stats["inconclusive"]

        def pct(part: int, whole: int) -> int:
            return round((part / whole) * 100) if whole > 0 else 0

        pass_cell = "NumberCellPositiveResult" if passed > 0 else "NumberCell"
        fail_cell = "NumberCellNegativeResult" if failed > 0 else "NumberCell"
        err_cell = "NumberCellErrorResult" if errors > 0 else "NumberCell"
        inc_cell = "NumberCellInconclusiveResult" if inconclusive > 0 else "NumberCell"

        out = [
            '    <a name="TestOverview"></a>',
            '    <table class="SubHeadingTable">',
            "      <tr>",
            '        <td><div class="Heading2">Test Overview</div></td>',
            "      </tr>",
            "    </table>",
            '    <div class="Indentation">',
        ]
        out.extend(
            self._render_time_table(
                "Test begin: ",
                "Test end: ",
                self.begin_time,
                self.end_time,
                self.begin_timestamp,
                self.end_timestamp,
            )
        )
        out.extend(
            [
                '      <div class="Heading4">Statistics</div>',
                '      <div class="Indentation">',
                '        <table class="OverviewTable">',
                "          <tr>",
                '            <td class="DefineCell">Overall number of test cases </td>',
                f'            <td class="NumberCell" width="60">{total}</td>',
                '            <td class="DefaultCell"></td>',
                "          </tr>",
                "          <tr>",
                '            <td class="DefineCell">Executed test cases </td>',
                f'            <td class="NumberCell">{executed}</td>',
                f'            <td class="DefaultCell">{pct(executed, total)}% of all test cases</td>',
                "          </tr>",
                "          <tr>",
                '            <td class="DefineCell">Not executed test cases </td>',
                f'            <td class="NumberCell">{not_executed}</td>',
                f'            <td class="DefaultCell">{pct(not_executed, total)}% of all test cases</td>',
                "          </tr>",
                "          <tr>",
                '            <td class="DefineCell">Test cases passed </td>',
                f'            <td class="{pass_cell}">{passed}</td>',
                f'            <td class="{pass_cell}">{pct(passed, executed)}% of executed test cases</td>',
                "          </tr>",
                "          <tr>",
                '            <td class="DefineCell">Test cases failed </td>',
                f'            <td class="{fail_cell}">{failed}</td>',
                f'            <td class="{fail_cell}">{pct(failed, executed)}% of executed test cases</td>',
                "          </tr>",
            ]
        )
        if errors > 0:
            out.extend(
                [
                    "          <tr>",
                    '            <td class="DefineCell">Test cases with error </td>',
                    f'            <td class="{err_cell}">{errors}</td>',
                    f'            <td class="{err_cell}">{pct(errors, executed)}% of executed test cases</td>',
                    "          </tr>",
                ]
            )
        if inconclusive > 0:
            out.extend(
                [
                    "          <tr>",
                    '            <td class="DefineCell">Test cases inconclusive </td>',
                    f'            <td class="{inc_cell}">{inconclusive}</td>',
                    f'            <td class="{inc_cell}">{pct(inconclusive, executed)}% of executed test cases</td>',
                    "          </tr>",
                ]
            )
        out.extend(
            [
                "        </table>",
                "      </div>",
                '      <div class="Heading4">Test Case Results</div>',
                '      <div class="Indentation">',
                '        <table class="OverviewTable">',
            ]
        )
        for idx, group in enumerate(self.groups, start=1):
            out.extend(self._render_overview_group(group, str(idx)))
        out.extend(["        </table>", "      </div>", "    </div>"])
        return out

    def _render_overview_group(self, group: TestGroup, number: str) -> list[str]:
        out: list[str] = []
        anchor = f"grp_{number}"
        if group.has_executed_cases:
            out.extend(
                [
                    "          <tr>",
                    f'            <td class="DefineCell"><b>{_esc(number)}</b></td>',
                    '            <td class="DefineCell"><b></b></td>',
                    f'            <td class="DefineCell" colspan="2"><a href="#{anchor}"><b>{_esc(group.name)}</b></a></td>',
                    "          </tr>",
                ]
            )
        else:
            out.extend(
                [
                    "          <tr>",
                    f'            <td class="DefineCell"><b>{_esc(number)}</b></td>',
                    '            <td class="DefineCell"><b></b></td>',
                    f'            <td class="DefineCell"><b>{_esc(group.name)}</b></td>',
                    '            <td class="DefineCell">not executed</td>',
                    "          </tr>",
                ]
            )

        child_idx = 0
        for item in group.items:
            if isinstance(item, TestGroup):
                child_idx += 1
                out.extend(self._render_overview_group(item, f"{number}.{child_idx}"))
            else:
                if item.is_executed:
                    child_idx += 1
                    case_num = f"{number}.{child_idx}"
                    case_anchor = f"tc_{case_num}"
                    cell_class = _RESULT_CELL_CLASS[item.verdict]
                    cell_text = _RESULT_CELL_TEXT[item.verdict]
                    out.extend(
                        [
                            "          <tr>",
                            f'            <td class="DefineCell">{_esc(case_num)}</td>',
                            f'            <td class="DefaultCell">{_esc(item.tc_id)}</td>',
                            f'            <td class="DefaultCell"><a href="#{case_anchor}">{_esc(item.name)}</a></td>',
                            f'            <td class="{cell_class}">{_esc(cell_text)}</td>',
                            "          </tr>",
                        ]
                    )
                else:
                    label = f"{item.tc_id} {item.name}".strip()
                    out.extend(
                        [
                            "          <tr>",
                            '            <td class="DefineCell"></td>',
                            '            <td class="DefaultCell"></td>',
                            f'            <td class="DefaultCell">{_esc(label)}</td>',
                            '            <td class="DefaultCell">not executed</td>',
                            "          </tr>",
                        ]
                    )
        return out

    def _render_module_info(self) -> list[str]:
        out = [
            '    <a name="TestModuleInfo"></a>',
            '    <table class="SubHeadingTable">',
            "      <tr>",
            '        <td class="LinkCell"><a class="Undecorated" id="lnk_mod" href="javascript:void(0)" onclick="toggleSection(\'mod\', this)">[&#8722;]</a></td>',
            '        <td><div class="Heading2">Test Module Information</div></td>',
            "      </tr>",
            "    </table>",
        ]
        if self.preparation:
            out.extend(self._render_module_phase(self.preparation, "div_mod.p"))
        if self.completion:
            out.extend(self._render_module_phase(self.completion, "div_mod.c"))
        return out

    def _render_module_phase(self, phase: ModulePhase, div_id: str) -> list[str]:
        out = [
            f'    <div id="{div_id}">',
            '      <table class="TestGroupHeadingBackground">',
            "        <tr>",
            f'          <td><big class="Heading3">{_esc(phase.title)}</big></td>',
            "        </tr>",
            "      </table>",
            '      <div class="Indentation">',
        ]
        out.extend(
            self._render_time_table(
                phase.begin_label,
                phase.end_label,
                phase.begin_time,
                phase.end_time,
                phase.begin_timestamp,
                phase.end_timestamp,
            )
        )
        if phase.blocks:
            out.extend(
                [
                    '        <table class="ResultTable">',
                    "          <tr>",
                    '            <th class="TableHeadingCell" width="1px">Timestamp</th>',
                    '            <th class="TableHeadingCell" width="1px">Test Step</th>',
                    '            <th class="TableHeadingCell" width="auto">Description</th>',
                    '            <th class="TableHeadingCell" width="1px">Result</th>',
                    "          </tr>",
                    '          <tr><td class="PatternSeparator" colspan="4"></td></tr>',
                ]
            )
            for idx, block in enumerate(phase.blocks, start=1):
                bg_class = _BLOCK_BG_CLASS[block.verdict]
                status_text = _CASE_HEADING_TEXT[block.verdict]
                out.extend(
                    [
                        f'          <tr class="{bg_class}">',
                        f'            <td style="text-indent: 20px;" class="ResultBlockHeading" colspan="4"><big class="Heading4">{idx}. {_esc(block.title)}: {_esc(status_text)}</big></td>',
                        "          </tr>",
                    ]
                )
                for step in block.steps:
                    out.extend(
                        [
                            "          <tr>",
                            f'            <td style="text-indent: 20px;" class="DefineCell">{_esc(_fmt_ts(step.timestamp))}</td>',
                            f'            <td class="NumberCell">{_esc(step.step_type)}</td>',
                            f'            <td class="DefaultCell">{_esc(step.description)}</td>',
                            f'            <td class="{step.resolved_cell_class()}">{_esc(step.result)}</td>',
                            "          </tr>",
                        ]
                    )
                out.append('          <tr><td class="PatternSeparator" colspan="4"></td></tr>')
            out.append("        </table>")
        out.extend(["      </div>", "    </div>"])
        return out

    def _render_details(self) -> list[str]:
        out = [
            '    <table class="SubHeadingTable">',
            "      <tr>",
            '        <td><big class="Heading2">Test Case Details</big></td>',
            "      </tr>",
            "    </table>",
        ]
        for idx, group in enumerate(self.groups, start=1):
            if group.has_executed_cases:
                out.extend(self._render_detail_group(group, str(idx)))
        return out

    def _render_detail_group(self, group: TestGroup, number: str) -> list[str]:
        anchor = f"grp_{number}"
        out = [
            '    <table class="GroupHeadingTable">',
            "      <tr>",
            f'        <td class="LinkCell"><a class="Undecorated" id="lnk_{_esc(number)}" href="javascript:void(0)" onclick="toggleSection(\'{_esc(number)}\', this)">[&#8722;]</a></td>',
            f'        <td><big class="Heading3"><a name="{anchor}">{_esc(number)} Test Group: {_esc(group.name)}</a></big></td>',
            "      </tr>",
            "    </table>",
            f'    <div id="div_{_esc(number)}">',
            '      <div class="Indentation"></div>',
            "    </div>",
        ]

        child_idx = 0
        for item in group.items:
            if isinstance(item, TestGroup):
                child_idx += 1
                if item.has_executed_cases:
                    out.extend(self._render_detail_group(item, f"{number}.{child_idx}"))
            elif item.is_executed:
                child_idx += 1
                out.extend(self._render_detail_case(item, f"{number}.{child_idx}"))

        out.extend(
            [
                '    <table class="GroupEndTable">',
                "      <tr>",
                f"        <td>End of Test Group: {_esc(group.name)}</td>",
                "      </tr>",
                "    </table>",
            ]
        )
        return out

    def _render_detail_case(self, case: TestCase, number: str) -> list[str]:
        anchor = f"tc_{number}"
        heading_class = _CASE_HEADING_CLASS[case.verdict]
        heading_status = _CASE_HEADING_TEXT[case.verdict]
        tc_prefix = f"Test Case {case.tc_id}: " if case.tc_id else "Test Case: "

        out = [
            "    <table>",
            "      <tr>",
            f'        <td class="LinkCell"><a class="Undecorated" id="lnk_{_esc(number)}" href="javascript:void(0)" onclick="toggleSection(\'{_esc(number)}\', this)">[&#8722;]</a></td>',
            f'        <td class="{heading_class}"><big class="Heading3">{_esc(number)} <a name="{anchor}">{_esc(tc_prefix)}{_esc(case.name)}</a>: {_esc(heading_status)}</big></td>',
            "      </tr>",
            "    </table>",
            f'    <div class="Indentation" id="div_{_esc(number)}">',
        ]
        if case.description:
            out.append(f"      <p>{_esc(case.description)}</p>")

        out.append('      <div class="Indentation">')
        out.extend(
            self._render_time_table(
                "Test case begin: ",
                "Test case end: ",
                case.begin_time,
                case.end_time,
                case.begin_timestamp,
                case.end_timestamp,
            )
        )

        if case.check_statistics:
            out.append('        <div class="Heading4">Test Case Check Statistics</div>')
            out.append('        <div class="Indentation">')
            for idx, stat in enumerate(case.check_statistics, start=1):
                bg_class = _BLOCK_BG_CLASS[stat.verdict]
                stat_label = f"Check {_CASE_HEADING_TEXT[stat.verdict].lower()}"
                cid = stat.check_id or f"{number}#{idx}"
                out.extend(
                    [
                        f'          <table class="{bg_class}">',
                        "            <tr>",
                        f'              <td><big class="Heading4">{_esc(stat.name)} ({_esc(cid)}): {_esc(stat_label)}</big></td>',
                        "            </tr>",
                        "          </table>",
                        '          <div class="Indentation">',
                    ]
                )
                if stat.parameters:
                    out.extend(
                        [
                            '            <table class="CheckStatisticsTable">',
                            '              <tr><th class="TableHeadingCell" colspan="2">Parameters</th></tr>',
                        ]
                    )
                    for k, v in stat.parameters.items():
                        out.extend(
                            [
                                "              <tr>",
                                f'                <td class="DefineCell">{_esc(k)}</td>',
                                f'                <td class="DefaultCell">{_esc(v)}</td>',
                                "              </tr>",
                            ]
                        )
                    out.append("            </table>")
                if stat.statistics:
                    out.extend(
                        [
                            '            <table class="CheckStatisticsTable">',
                            '              <tr><th class="TableHeadingCell" colspan="2">Statistics</th></tr>',
                        ]
                    )
                    for k, v in stat.statistics.items():
                        out.extend(
                            [
                                "              <tr>",
                                f'                <td class="DefineCell">{_esc(k)}</td>',
                                f'                <td class="DefaultCell">{_esc(v)}</td>',
                                "              </tr>",
                            ]
                        )
                    out.append("            </table>")
                out.extend(
                    [
                        '            <table class="DefaultTable"><tr><td class="PatternSeparator"></td></tr></table>',
                        "          </div>",
                    ]
                )
            out.append("        </div>")
        out.append("      </div>")

        out.extend(
            [
                '      <table class="TestGroupHeadingBackground">',
                "        <tr>",
                '          <td><big class="Heading3">Main Part of Test Case</big></td>',
                "        </tr>",
                "      </table>",
                '      <div class="Indentation">',
                '        <table class="ResultTable">',
                "          <tr>",
                '            <th class="TableHeadingCell" width="1px">Timestamp</th>',
                '            <th class="TableHeadingCell" width="1px">Test Step</th>',
                '            <th class="TableHeadingCell" width="auto">Description</th>',
                '            <th class="TableHeadingCell" width="1px">Result</th>',
                "          </tr>",
            ]
        )
        for step in case.steps:
            out.extend(
                [
                    "          <tr>",
                    f'            <td class="DefineCell">{_esc(_fmt_ts(step.timestamp))}</td>',
                    f'            <td class="NumberCell">{_esc(step.step_type)}</td>',
                    f'            <td class="DefaultCell">{_esc(step.description)}</td>',
                    f'            <td class="{step.resolved_cell_class()}">{_esc(step.result)}</td>',
                    "          </tr>",
                ]
            )
        out.extend(["        </table>", "      </div>", "    </div>"])
        return out


__all__ = [
    "CheckStatistic",
    "HardwareInterface",
    "HardwareSection",
    "LogRecording",
    "ModulePhase",
    "REPORT_CSS",
    "REPORT_JS",
    "ResultBlock",
    "StepEntry",
    "TestCase",
    "TestGroup",
    "TestReport",
    "Verdict",
]

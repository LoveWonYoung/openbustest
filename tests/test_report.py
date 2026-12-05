"""Tests for openbustest.runner.report CANoe-style HTML report generator."""

from __future__ import annotations

from pathlib import Path

from openbustest.runner.report import (
    HardwareInterface,
    ResultBlock,
    StepEntry,
    TestReport,
    Verdict,
)


def test_render_full_canoe_style_report(tmp_path: Path) -> None:
    report = TestReport(
        title="Autosar_NM_Test",
        begin_time="2026-10-10 09:51:27",
        end_time="2026-10-10 09:51:46",
        begin_timestamp=3.252378,
        end_timestamp=22.156575,
    )
    report.add_hardware_section(
        "CAN Channel Interfaces",
        [HardwareInterface("1", "VN1640", "579722", "23.10.10", "23.10.18")],
    )
    report.add_log_recording(5.532378, 17.156575, r"..\..\log\TC_NM_010.blf")
    report.set_preparation(
        begin_time="2026-10-10 09:51:27",
        end_time="2026-10-10 09:51:30",
        begin_timestamp=3.252378,
        end_timestamp=5.452378,
        blocks=[
            ResultBlock(
                title="PreCondition",
                verdict=Verdict.PASS,
                steps=[StepEntry(5.452378, "INFO", "DUT最小周期[200]", "-")],
            )
        ],
    )
    report.set_completion(
        begin_time="2026-10-10 09:51:46",
        end_time="2026-10-10 09:51:46",
        begin_timestamp=22.156575,
        end_timestamp=22.156575,
        blocks=[ResultBlock(title="PostCondition", verdict=Verdict.PASS)],
    )

    root = report.add_group("Autosar_NM_Test")
    sub = root.add_group("状态跳转测试")
    tc = sub.add_case(
        "验证ECU从BSM到RMS到NOS",
        tc_id="TC_NM_010",
        description="验证ECU从BSM到RMS到NOS",
        verdict=Verdict.PASS,
        begin_time="2026-10-10 09:51:30",
        end_time="2026-10-10 09:51:46",
        begin_timestamp=5.452378,
        end_timestamp=22.156575,
    )
    tc.add_check_statistic(
        "No Value Change",
        verdict=Verdict.PASS,
        parameters={"Type of check": "No Value Change"},
        statistics={"Number of failures": "0"},
    )
    tc.add_step("发送网络报文尝试唤醒ECU", timestamp=5.602378)
    tc.info("进入NOS", timestamp=7.160847)
    tc.pass_step("ECU成功从RMS进入NOS", timestamp=12.156575)

    sub.add_case("验证ECU从BSM到RMS到RSS", tc_id="TC_NM_011")

    stats = report.compute_statistics()
    assert stats == {
        "total": 2,
        "executed": 1,
        "not_executed": 1,
        "passed": 1,
        "failed": 0,
        "errors": 0,
        "inconclusive": 0,
    }
    assert report.resolved_overall_verdict() == Verdict.PASS

    out_file = report.save(tmp_path / "report.html")
    html = out_file.read_text(encoding="utf-8")

    assert "Report: Autosar_NM_Test" in html
    assert '<td class="PositiveResult">Test passed</td>' in html
    assert "VN1640" in html
    assert "TC_NM_010" in html
    assert "1.1.1" in html
    assert "No Value Change (1.1.1#1): Check passed" in html
    assert 'class="PositiveResultCell">pass</td>' in html
    assert "not executed" in html
    assert "toggleSection" in html
    assert "document.all" not in html


def test_overall_verdict_and_html_escaping() -> None:
    report = TestReport(title="UDS <Diag> & Test")
    grp = report.add_group("UDS")
    tc = grp.add_case("Read DID <F190>", tc_id="TC_001")
    tc.fail_step("Expected 62 F1 90, got <7F 22 31>", timestamp=1.25)

    assert report.resolved_overall_verdict() == Verdict.FAIL
    html = report.render_html()
    assert '<td class="NegativeResult">Test failed</td>' in html
    assert "UDS &lt;Diag&gt; &amp; Test" in html
    assert "Expected 62 F1 90, got &lt;7F 22 31&gt;" in html
    assert 'class="NegativeResultCell">fail</td>' in html

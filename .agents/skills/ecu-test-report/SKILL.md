---
name: ecu-test-report
description: >-
  使用 bus_mcp.report 生成 Vector CANoe 风格的独立 HTML 测试报告（含总览统计、锚点目录、硬件/日志信息、可折叠用例详情、检查统计与打印样式）。
  当用户要求“生成测试报告”、“把刚才的测试结果导出成 HTML 报告”、“做一份 CANoe 风格的报告”或在 pytest/实测完成后输出可视化测试报告时使用此技能。
---

# ECU CANoe 风格 HTML 测试报告生成规范（基于 `bus_mcp.report`）

本技能用于在完成 ECU 实测（通过 `bus-mcp` MCP 工具或 `pytest` 自动化脚本）后，调用 `bus_mcp.report` 模块生成单文件、可折叠、可打印的 Vector CANoe 风格 HTML 测试报告。

## 1. 核心原则

1. **优先直接调用 MCP 工具 `report_generate` 一步出报告（最快、免写脚本）**：
   - MCP 工具 `report_generate` 内部直接调用 `bus_mcp.report.TestReport`，并已完整支持 `hardware`、`preparation_steps`、`cases`（含 `group` 分组、`tc_id`、`steps`、`checks` 检查统计块）。
   - **批量扫描场景极速出报告**：若刚执行过 `lin_uds_scan_dids`、`can_uds_scan_dids` 或 `lin_scan_nads`，直接传 `include_recent_scans=True`（可配 `scan_session_id`），服务端会自动从缓存汇总“NAD 发现 + 扫描覆盖 + 去重后的命中 DID 详情与检查统计”，**严禁把几十条扫描结果重新手敲成数千 Token 的 JSON**！
   - 在通过 MCP 完成实测后，**优先直接调用一次 `report_generate` 生成 HTML 报告**，无需额外手写 `scripts/gen_report_*.py` 脚本，更**严禁在磁盘上递归搜索 `bus_mcp` 安装目录**或试探报告 HTML 结构。
   - 仅当需要在脱离 MCP 的独立 `pytest` 工程中自动产出报告、或需要更细粒度的自定义嵌套子分组时，再编写 Python 代码调用 `bus_mcp.report.TestReport`。
2. **禁止手写 HTML/CSS**：
   - 严禁在对话或临时脚本中手拼 HTML 标签或复制粘贴大段 CSS。
3. **数据真实、严禁编造**：
   - 报告中的用例结论（`Verdict`）、请求/响应报文、NRC、时间戳、硬件信息必须来自**本次实际执行结果**。
   - 未执行的计划用例可写入报告并保留默认状态 `Verdict.NOT_EXECUTED`，会自动计入 `Not executed test cases` 统计并在目录中显示为 `not executed`。
4. **默认输出路径与命名**：
   - 若用户未指定路径，默认输出到项目根目录下的 `reports/` 目录，文件名格式建议：
     `RPST_<用例或场景名>_<YYYY-MM-DD_HH.MM.SS>.html`
   - 若用户指定了目录或文件名，按用户要求保存。
5. **字段尽量完整**：
   - 硬件信息：优先填入实际使用的后端/通道/设备型号（如 `Toomoss 504`、`VN1640`、`PCAN`、`TC1016`）与驱动/ABI 版本。
   - 日志文件：如果测试中开启了 `log_start` / `log_stop`，把生成的日志文件路径和起止时间填进 `report.add_log_recording(...)`。
   - 步骤记录：每条关键动作（发送报文、UDS 请求/响应、状态检查、断言结果）都写入步骤列表，便于回溯排错。

## 2. `bus_mcp.report` 核心 API 速查

| 类 / 方法 | 用途 | 常用参数 |
|---|---|---|
| `TestReport(title, ...)` | 报告根节点 | `title`, `begin_time`, `end_time`, `begin_timestamp`, `end_timestamp`, `overall_verdict`（留空则自动汇总） |
| `report.add_hardware_section(title, interfaces)` | 硬件接口表 | `title="CAN Channel Interfaces"`, `[HardwareInterface(channel, device, serial_number, driver_dll_version, driver_version)]` |
| `report.add_log_recording(start_time, end_time, file_path)` | 日志/录像文件表 | `start_time`, `end_time`, `file_path` |
| `report.set_preparation(...)` / `report.set_completion(...)` | 模块前置 / 后置条件 | `begin_time`, `end_time`, `begin_timestamp`, `end_timestamp`, `blocks=[ResultBlock(...)]` |
| `report.add_group(name)` / `group.add_group(name)` | 嵌套测试分组 | 返回 `TestGroup`，支持任意层级（自动编号 `1`、`1.1`、`1.1.1`） |
| `group.add_case(name, ...)` | 添加测试用例 | `name`, `tc_id`, `description`, `verdict`（默认 `NOT_EXECUTED`）, `begin_time`, `end_time`, `begin_timestamp`, `end_timestamp` |
| `tc.add_step(desc, ...)` | 普通步骤（`STEP`） | `description`, `step_type="STEP"`, `result="-"`, `timestamp=0.0`, `verdict=None` |
| `tc.info(desc, timestamp=...)` | 信息日志（`INFO`） | 适合记录 UDS 原始收发报文、状态轮询结果 |
| `tc.pass_step(desc, timestamp=...)` | 通过断言（`Pass` / 绿底 `pass`） | 若用例尚未设置结论，会自动将用例结论置为 `Verdict.PASS` |
| `tc.fail_step(desc, timestamp=...)` | 失败断言（`Fail` / 红底 `fail`） | 自动将用例结论置为 `Verdict.FAIL` |
| `tc.warn_step(desc, timestamp=...)` | 警告步骤（`Warning` / 黄底） | 不改变用例通过状态，仅高亮提示 |
| `tc.add_check_statistic(name, ...)` | 检查统计块 | `name`, `verdict`, `parameters={...}`, `statistics={...}` |
| `report.save(path)` | 导出独立 HTML 文件 | 自动创建父目录，返回 `Path` |

### `Verdict` 枚举值与配色映射

- `Verdict.PASS`：绿色（通过）
- `Verdict.FAIL`：亮红色（失败）
- `Verdict.ERROR`：深红色（运行错误/异常）
- `Verdict.INCONCLUSIVE`：橙色（结果未决）
- `Verdict.WARNING`：黄色（警告）
- `Verdict.NONE`：深灰色（无结论）
- `Verdict.NOT_EXECUTED`：浅灰（未执行，不生成详情块，仅在 Overview 展示）

## 3. 标准生成模板

### 场景 A：MCP 交互实测完成后，直接生成报告

使用 `uv run python -c "..."` 或在项目临时/脚本文件中组装本次实测数据并导出：

```python
from datetime import datetime
from bus_mcp.report import (
    HardwareInterface,
    ResultBlock,
    StepEntry,
    TestReport,
    Verdict,
)

now = datetime.now()
report = TestReport(
    title="ECU_UDS_Diag_Test",
    begin_time="2026-11-27 11:00:00",
    end_time=now.strftime("%Y-%m-%d %H:%M:%S"),
    begin_timestamp=0.0,
    end_timestamp=12.450000,
)

report.add_hardware_section(
    "CAN Channel Interfaces",
    [
        HardwareInterface(
            channel="0",
            device="Toomoss 504",
            serial_number="-",
            driver_dll_version="ABI v12",
            driver_version="preset_rs",
        )
    ],
)

report.set_preparation(
    blocks=[
        ResultBlock(
            title="PreCondition",
            verdict=Verdict.PASS,
            steps=[StepEntry(0.100000, "INFO", "打开 CAN-FD 通道 500k/2M 成功", "-")],
        )
    ]
)

root = report.add_group("UDS 诊断测试")
tc1 = root.add_case(
    "读取车辆识别码 VIN (DID F190)",
    tc_id="TC_UDS_001",
    description="发送 22 F1 90，验证 ECU 返回正响应 62 F1 90",
    begin_time="2026-11-27 11:00:01",
    end_time="2026-11-27 11:00:02",
    begin_timestamp=1.000000,
    end_timestamp=2.120000,
)
tc1.add_step("发送 UDS 请求: 22 F1 90 (Physical 0x73A -> 0x7BA)", timestamp=1.050000)
tc1.info("收到响应: 62 F1 90 4C 53 35 ...", timestamp=1.085000)
tc1.pass_step("响应前缀 62 F1 90 匹配，长度正确", timestamp=1.086000)

out = report.save(f"reports/RPST_ECU_UDS_Diag_{now.strftime('%Y-%m-%d_%H.%M.%S')}.html")
print(f"Report saved to: {out.resolve()}")
```

### 场景 B：集成到 `pytest` 自动化脚本中

若用户在编写 `pytest` 脚本时希望每次运行自动产出 CANoe 风格报告，可在 `conftest.py` 或测试模块的 `scope="module"` / `scope="session"` fixture 中维护一个 `TestReport` 实例，在每个用例里记录步骤，并在 `finally` 中调用 `report.save(...)`（确保即使有用例失败也能生成完整报告）。

## 4. 生成后检查

1. 使用项目环境执行生成脚本（例如 `uv run python ...`），确认退出码为 `0`。
2. 确认目标 `.html` 文件已生成且非空。
3. 在回复中向用户提供生成报告的可点击路径（`file:///` 链接）以及统计摘要（总用例数、已执行、通过/失败数、总结论）。

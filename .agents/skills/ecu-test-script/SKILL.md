---
name: ecu-test-script
description: >-
  在使用 bus-mcp 完成 CAN/CAN-FD/LIN/UDS 实测后，将验证通过的测试流程沉淀为可独立运行、可回归复用的 Python pytest 测试脚本。
  当用户要求“测完后留下测试脚本”、“把刚才的诊断/测试步骤写成自动化用例”或编写基于 bus_mcp.manager.BusManager 的硬件测试脚本时使用此技能。
---

# ECU 自动化测试脚本生成规范（基于 `bus-mcp` 包）

本技能用于将通过 `bus-mcp` MCP 工具验证过的总线/UDS 测试流程，转化为脱离 AI 与 MCP 服务也能独立执行的 `pytest` 自动化测试脚本。

## 1. 核心原则

1. **禁止拷贝 DLL 与底层 ctypes 代码**：
   - 严禁把 `preset_rs.py`、`preset_rs.dll`、`SecKey.dll` 或手写的 `ctypes` 绑定代码复制到测试项目中。
   - 测试项目通过 Python 依赖引入 `bus-mcp`（例如 `uv add` / `pip install`），脚本中统一使用高层接口：
     ```python
     from bus_mcp.manager import BusManager
     ```
2. **禁止硬编码本机路径**：
   - DLL 加载交由 `bus-mcp` 默认搜索顺序或环境变量（`PRESET_RS_DLL`、`SEC_KEY_DLL`）处理，不在脚本中写死 `C:\...` / `D:\...` 绝对路径。
   - 硬件参数（`backend`、`channel`、`toomoss_model`、波特率、UDS 寻址 ID）集中定义在脚本顶部配置区或 `conftest.py`，并支持通过环境变量覆盖。
3. **先实测、再落盘**：
   - 若用户要求“先测再留脚本”，先使用 MCP 工具按 `ecu-uds-diag` 规范在真实 ECU 上跑通步骤，再将**实际验证通过的请求序列、等待时间与预期响应**写入测试脚本，避免凭空猜测报文或 NRC。
4. **严格清理资源**：
   - 所有打开的会话、周期报文、异步日志必须在 `fixture` 的 `yield` 之后（或 `try ... finally` 中）调用 `manager.close_all()` 释放，防止用例失败后遗留占用硬件或未停止的周期发送线程。

## 2. MCP 工具与 `BusManager` 方法映射

`BusManager` 的参数格式（十六进制字符串如 `"22 F1 90"`、`"0x73A"`）与返回字典结构与 MCP 工具基本一致，仅注意关闭会话方法名的区别：

| MCP 工具名 | `BusManager` 方法 | 说明 |
|---|---|---|
| `library_info` | `manager.library_info()` | 检查 DLL 与 ABI 信息 |
| `open_can` | `manager.open_can(...)` | 返回 dict，取 `["session_id"]` |
| `open_lin` | `manager.open_lin(...)` | 返回 dict，取 `["session_id"]` |
| `close_session` | `manager.close(session_id)` | **注意方法名为 `close`** |
| *(全部清理)* | `manager.close_all()` | 释放所有会话、周期任务与底层设备 |
| `can_send` | `manager.can_send(session_id, ...)` | 发送单帧 CAN/CAN-FD |
| `can_periodic_start` | `manager.can_periodic_start(session_id, ...)` | 启动周期报文，取 `["periodic_id"]` |
| `can_periodic_stop` | `manager.can_periodic_stop(session_id, periodic_id)` | 停止周期报文 |
| `can_receive` | `manager.can_receive(session_id, ...)` | 读取缓存帧 |
| `can_status` | `manager.can_status(session_id)` | 查询总线状态 |
| `can_uds_request` | `manager.can_uds_request(session_id, ...)` | 发送 UDS 请求并获取响应 |
| `can_uds_scan_dids` | `manager.can_uds_scan_dids(session_id, ...)` | 批量扫描 CAN UDS 22 服务 DID |
| `can_uds_security_access` | `manager.can_uds_security_access(session_id, ...)` | 自动完成 27 服务解锁 |
| `security_generate_key` | `manager.security_generate_key(seed, ...)` | 单独计算安全密钥 |
| `lin_wakeup` / `lin_write` / `lin_read` / `lin_uds_request` | 同名方法 | LIN 唤醒、主站读写与 LIN UDS |
| `lin_uds_scan_dids` / `lin_scan_nads` | 同名方法 | 批量扫描 LIN DID / 发现响应节点 NAD |
| `log_start` / `log_filter` / `log_stop` | 同名方法 | 异步总线日志记录 |

常用 `can_uds_request` 返回字段：
- `res["success"]` (`bool`)：是否为正响应（含抑制正响应）
- `res["outcome"]` (`str`)：如 `"positive"`、`"negative"`、`"timeout"`
- `res["response"]` (`str`)：空格分隔的大写十六进制字符串，如 `"62 F1 90 31 32 33"`
- `res["response_bytes"]` (`list[int]`)：字节列表，便于精确切片断言
- `res["last_nrc_hex"]` (`str | None`)：负响应码，如 `"0x31"`、`"0x33"`
- `res["last_nrc_name"]` (`str | None`)：NRC 名称
- `res["error_message"]` (`str | None`)：异常/超时详情

## 3. 标准 `pytest` 脚本模板

默认将生成的测试脚本放入项目 `tests/` 目录（如 `tests/test_<场景名>.py`），若用户指定了路径则按用户路径写入。

```python
"""<简要说明本测试脚本验证的 ECU 功能与场景>."""

from __future__ import annotations

import os
from typing import Iterator

import pytest
from bus_mcp.manager import BusManager

# ---- 硬件与寻址配置（支持环境变量覆盖） ----
BACKEND = os.getenv("ECU_BACKEND", "toomoss")
TOOMOSS_MODEL = int(os.getenv("ECU_TOOMOSS_MODEL", "504"))
CHANNEL = int(os.getenv("ECU_CHANNEL", "0"))
NOMINAL_BITRATE = int(os.getenv("ECU_NOMINAL_BITRATE", "500000"))
DATA_BITRATE = int(os.getenv("ECU_DATA_BITRATE", "2000000"))

PHYSICAL_ID = os.getenv("ECU_PHYSICAL_ID", "0x73A")
RESPONSE_ID = os.getenv("ECU_RESPONSE_ID", "0x7BA")
FUNCTIONAL_ID = os.getenv("ECU_FUNCTIONAL_ID", "0x7DF")
PADDING_BYTE = int(os.getenv("ECU_PADDING_BYTE", "0xCC"), 0)


@pytest.fixture(scope="module")
def bus() -> Iterator[tuple[BusManager, str]]:
    """打开 CAN-FD 会话，模块结束后自动释放所有硬件资源。"""
    manager = BusManager()
    kwargs = {
        "backend": BACKEND,
        "channel": CHANNEL,
        "nominal_bitrate": NOMINAL_BITRATE,
        "data_bitrate": DATA_BITRATE,
        "is_fd": True,
        "brs": True,
    }
    if BACKEND == "toomoss":
        kwargs["toomoss_model"] = TOOMOSS_MODEL

    session = manager.open_can(**kwargs)
    session_id = session["session_id"]
    try:
        yield manager, session_id
    finally:
        manager.close_all()


def uds_req(
    bus: tuple[BusManager, str],
    request: str,
    *,
    functional: bool = False,
    timeout_ms: int = 2000,
) -> dict:
    """统一封装常用 UDS 请求参数。"""
    manager, session_id = bus
    return manager.can_uds_request(
        session_id=session_id,
        request=request,
        physical_id=PHYSICAL_ID,
        response_id=RESPONSE_ID,
        functional_id=FUNCTIONAL_ID,
        functional=functional,
        padding_enabled=True,
        padding_byte=PADDING_BYTE,
        timeout_ms=timeout_ms,
    )


def test_read_vin_did_f190(bus: tuple[BusManager, str]) -> None:
    """验证读取 DID F190 返回正响应 62 F1 90。"""
    res = uds_req(bus, "22 F1 90")
    assert res["success"], f"UDS 请求失败: {res}"
    assert res["response"].startswith("62 F1 90"), f"响应前缀不匹配: {res['response']}"


def test_extended_session_and_security_access(bus: tuple[BusManager, str]) -> None:
    """验证切换扩展会话并完成 27 01 安全解锁。"""
    res_session = uds_req(bus, "10 03")
    assert res_session["success"], f"切换扩展会话失败: {res_session}"
    assert res_session["response"].startswith("50 03")

    manager, session_id = bus
    res_sec = manager.can_uds_security_access(
        session_id=session_id,
        security_level="0x01",
        physical_id=PHYSICAL_ID,
        response_id=RESPONSE_ID,
        padding_enabled=True,
        padding_byte=PADDING_BYTE,
    )
    assert res_sec["success"], f"安全访问解锁失败: {res_sec}"
```

## 4. 常见场景编写要点

- **负响应（NRC）断言**：
  测试安全拦截或非法参数时，断言 `not res["success"]` 且 `res["last_nrc_hex"] == "0x33"`（或对应期望 NRC），避免仅靠 `not res["success"]` 把超时误判为通过。
- **周期报文 / TesterPresent**：
  在用例中用 `try ... finally` 包裹 `can_periodic_start` 和 `can_periodic_stop`，确保单条用例退出时停止周期发送，不污染后续用例。
- **休眠 ECU 唤醒容错**：
  若被测 ECU 需要 NM 报文唤醒，在 fixture 中用 `can_periodic_start` 发送唤醒帧并短暂停留或轮询 `can_receive` 确认总线活跃后再开始 UDS 用例；切勿把唤醒初期无 ACK 导致的单帧发送异常直接判为硬件损坏。
- **多用例复用**：
  若同一测试项目存在多个测试文件，优先将 `bus` fixture 和 `uds_req` 辅助函数抽离到 `tests/conftest.py`。

## 5. 运行与验证规范

1. **优先复用已有脚本**：
   - 若对应测试场景在 `tests/` 下已有现成脚本，后续回归测试或重复验证时**优先直接执行脚本**，避免再次通过 MCP 逐条发报文。
2. **静态检查（生成后必做）**：
   生成脚本后，至少执行语法检查（不占用硬件）：
   ```powershell
   uv run python -m py_compile tests/test_<场景名>.py
   ```
3. **直接执行脚本（跳过 MCP 提速回放）**：
   - **硬件独占提醒**：如果当前会话刚通过 MCP 工具打开过硬件通道，**必须先调用 MCP 的 `close_session` 释放设备句柄**，再执行脚本，否则新进程中的 `open_can` / `open_lin` 会因 USB 设备被占用而失败。
   - **避免重复联网拉包（关键提速）**：
     - 严禁在同一任务中反复执行带 `git+https://...` 的 `uv run --with`（每次都会联网检查远端仓库并构建临时环境，单次白耗数十秒）。
     - **方式 A（首选：项目已有 `.venv` 或已安装 `bus-mcp` 依赖）**：
       ```powershell
       uv run pytest tests/test_<场景名>.py -v -s
       ```
     - **方式 B（临时目录且本机已有缓存：强制 `--offline` 跳过联网）**：
       ```powershell
       uv run --offline --with pytest --with "git+https://gitee.com/lovewonyoung/busmcp-py.git" pytest tests/test_<场景名>.py -v -s
       ```
       若首次无缓存，可去掉 `--offline` 跑一次，或直接在该目录一次性 `uv venv` + `uv pip install pytest "git+https://gitee.com/lovewonyoung/busmcp-py.git"`（或本地源码可编辑安装 `uv pip install -e D:\GitHub\busmcp-py pytest`），后续直接运行 `.venv\Scripts\pytest.exe`（启动 < 1 秒）。
   - **分层验证，避免反复全量重跑耗时扫描**：
     - 全量范围扫描用例务必标记 `@pytest.mark.slow`。验证脚本正确性时，先跑轻量用例 `pytest ... -m "not slow"`，确认全部通过后再按需运行一次 `-m "slow"`，避免因个别断言微调而重复等待分钟级硬件遍历。

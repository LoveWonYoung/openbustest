---
name: ecu-uds-diag
description: >-
  使用 bus-mcp 对目标 ECU 进行 CAN/CAN-FD 收发与 UDS 诊断（如 10/11/14/19/22/2E/27/31/3E 服务）。
  当用户要求连接 toomoss、读取 DID（如 22 F1 90）、读取或清除故障码、发送报文或排查总线状态时使用此技能。
---

# ECU UDS 诊断技能规范

通过 `bus-mcp` MCP 工具与硬件交互时，除非用户明确指定其他参数，严格遵循以下默认配置与工作流。

## 1. 默认硬件与寻址参数

- **硬件与通道 (`open_can`)**:
  - `backend`: `"toomoss"`
  - `toomoss_model`: 默认 `504`（可选 `403` / `504` / `505`，仅当用户明确指定其他图莫斯型号时传入）
  - `channel`: `0`
  - `nominal_bitrate`: `500000` (500 kbps)
  - `data_bitrate`: `2000000` (2 Mbps)
  - `is_fd`: `True`
  - `brs`: `True`
- **UDS 寻址 (`can_uds_request`)**:
  - `physical_id`: `"0x73A"`（物理请求 ID）
  - `response_id`: `"0x7BA"`（响应 ID）
  - `functional_id`: `"0x7DF"`（功能请求 ID）
  - `padding_enabled`: `True` (`padding_byte`: `0xCC`)
- **LIN 通道与 UDS 寻址 (`open_lin` / `lin_uds_request`)**:
  - `backend`: `"toomoss"`，`toomoss_model`: `504`，`channel`: `0`，`baudrate`: `19200`，`master_mode`: `True`
  - `protocol`: 默认优先 `"2.0"`（若目标 ECU 返回 `LIN checksum error`，立即尝试切换 `"2.1"` 或 `"1.3"`，不要在错误协议下反复重试）
  - `nad`: 广播寻址 `0x7F`、功能寻址 `0x7E`、单节点物理寻址 `0x01..0x7D`（未知节点 NAD 时调用 `lin_scan_nads` 自动发现）
  - **注意**：`can_status` 仅适用于 CAN 会话，严禁对 LIN 会话调用 `can_status`。

## 2. 标准执行流程

1. **检查与复用会话**：
   - 先调用 `list_sessions` 检查是否已有打开的 CAN/LIN 会话。
   - 若已有匹配的 `session_id`，**直接复用**，严禁重复调用 `open_can` / `open_lin`。
   - 若无活动会话，按上述默认参数调用 `open_can` 或 `open_lin`（如遇 DLL 未加载不确定情况，可先调 `library_info`）。
   - 若用户同时要求“实测 + 留脚本 + 出报告”，在首轮并行加载 `ecu-test-script` 和 `ecu-test-report` 技能，避免中途返工。
2. **ECU 唤醒与首帧发送容错（CAN NM / LIN Break）**：
   - **CAN 休眠唤醒**：当目标 ECU 处于休眠状态、需要通过 CAN 网络管理（NM）报文或唤醒帧唤醒时，由于休眠期间总线上尚无节点回 ACK，**前面发送的几帧数据由发送接口（如 `can_send`）返回发送错误属于正常现象**，不要直接判定为硬件故障、接线错误或立即关闭/重开会话。遇到此类初期发送报错时，应继续重试发送几帧，或优先使用 `can_periodic_start` 周期发送唤醒/NM 报文，待 ECU 唤醒并开始正常应答后，再执行 UDS 诊断请求。仅当多次重试后依然持续报错，或 `can_status` 显示持续 Bus-Off/驱动异常时，才按总线故障排查。
   - **LIN 休眠唤醒**：LIN 诊断前先调用 `lin_wakeup(session_id)`（或在 `lin_scan_nads` / `lin_uds_scan_dids` 中设置 `wakeup_first=True`）发送 Break 唤醒脉冲并等待约 50ms 再发诊断请求。若单条请求偶发超时/校验和错误，底层 `bus-mcp` 已自动等待 `recovery_ms` 恢复窗口，**无需频繁 `close_session` + `open_lin` 重开会话**。
3. **发送 UDS 请求与批量扫描**：
   - 单条请求：调用 `can_uds_request` 或 `lin_uds_request`（如 `request="22 F1 90"`）。
   - 若使用 CAN 功能寻址（如 `10 03`、`85 02`、`28 03 03`、`3E 80` 广播），设置 `functional=True`。
   - **批量 DID 扫描（严禁手写逐条循环）**：
     - 优先调用原生批量工具 `can_uds_scan_dids` / `lin_uds_scan_dids`（单次最多 4096 个 DID，自动汇总正响应、ASCII 预览、NRC 统计与重试）。
     - **防漏扫策略**：当用户未明确指定 DID 扫描范围（如“扫描 22 服务 DID”）时，不要只盲扫 `F000-F1FF`；先用 `step=256` 快速探测高频区段偏移（如 `start_did="0xF089", end_did="0xFF89", step=256` 仅需 16 次请求即可探出 `F0xx..FFxx` 哪些高字节块有响应），再对命中的有效区段执行全量扫描。
   - **安全访问解锁（`27` 服务）**：可直接调用 `can_uds_security_access(session_id=..., security_level="0x01", physical_id="0x73A", response_id="0x7BA")`（支持 `0x01` APP / `0x11` BOOT 等级，自动完成 `27 <level>` 请求种子、`SecKey.dll` 计算密钥与 `27 <level+1>` 发送密钥），或单独调用 `security_generate_key` 计算密钥。
4. **周期维持（TesterPresent）**：
   - 若需要长时间保持非默认会话（如 `10 03` 扩展会话），可使用 `can_periodic_start` 发送周期为 `2000` ms 的功能寻址帧（`can_id="0x7DF"`, `data="02 3E 80 00 00 00 00 00"`, `is_fd=True`, `brs=True`）。
5. **保持会话生命周期**：
   - 单次任务完成后，**默认保留 `session_id` 不要调用 `close_session`**，以便用户后续连续发送诊断指令，除非用户明确说“关闭通道/断开连接”。

## 3. 响应解析与呈现规范

收到 `can_uds_request` 返回后，必须同时展示：
1. **原始报文**：请求 Hex 与响应 Hex（例如 `62 F1 90 ...`）。
2. **业务解析**：
   - **正响应（`SID + 0x40`）**：
     - `22` 服务（响应 `62 <DID_H> <DID_L> <Data...>`）：剥离前 3 字节，按 [did_table.md](./references/did_table.md) 规则解析为 ASCII 字符串或物理量。
     - `19 02` 服务（响应 `59 02 <StatusAvailabilityMask> [DTC_H DTC_M DTC_L Status]...`）：按每 4 字节一组拆解 DTC 码（3 字节）与状态位（1 字节，按 ISO 14229 解析 bit0 `testFailed`、bit3 `confirmedDTC` 等）。
   - **负响应（`7F <SID> <NRC>`）**：明确指出对应的 ISO 14229 NRC 含义（常见 NRC 见 [did_table.md](./references/did_table.md)）。
3. **无响应/超时自动排查**：
   - 若发生超时，自动调用一次 `can_status` 查看总线状态（是否 Bus-Off、被动错误或高负载），并调用 `can_receive(max_frames=20)` 确认总线上是否有报文活动。
4. **提示当前 Web 工作台地址**：
   - 首次开启会话或汇总测试结果时，附上当前实例返回的 `workbench_url`（若未获取可调用 `workbench_info`），避免多实例同时运行时用户打开旧端口看不到测试记录。

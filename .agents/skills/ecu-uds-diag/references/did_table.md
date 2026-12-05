# 常用 DID 与 NRC 参考字典

> 你可以在此文件中补充项目专属的 DID、Routine ID (31 服务) 与安全等级说明。AI 仅在需要解析具体数据时才会按需读取此文件。

## 1. 标准与项目常用 DID 表 (Service `0x22` / `0x2E`)

| DID (Hex) | 名称 | 长度 (Bytes) | 数据类型 / 解析规则 |
| :--- | :--- | :--- | :--- |
| `F1 86` | 当前诊断会话 (ActiveDiagnosticSession) | 1 | `0x01`: 默认会话, `0x02`: 编程会话, `0x03`: 扩展会话 |
| `F1 87` | 车厂零件号 (VehicleManufacturerSparePartNumber) | 变长 | ASCII 字符串（去除尾部 `0x00` 或空格填充） |
| `F1 88` | 车厂 ECU 软件号 (VehicleManufacturerECUSoftwareNumber) | 变长 | ASCII 字符串 |
| `F1 89` | 车厂 ECU 软件版本号 (VehicleManufacturerECUSoftwareVersionNumber) | 变长 | ASCII 字符串 |
| `F1 8A` | 系统供应商标识符 (SystemSupplierIdentifier) | 变长 | ASCII 字符串 |
| `F1 8B` | ECU 制造日期 (ECUManufacturingDate) | 3/4 | BCD 编码（如 `26 11 15` -> 2026-11-15） |
| `F1 8C` | ECU 序列号 (ECUSerialNumber) | 变长 | ASCII 字符串 |
| `F1 90` | 车辆识别代号 (VIN) | 17 | 17 字节 ASCII 字符串 |
| `F1 91` | 车厂 ECU 硬件号 (VehicleManufacturerECUHardwareNumber) | 变长 | ASCII 字符串 |
| `F1 93` | 供应商 ECU 硬件版本号 | 变长 | ASCII 字符串 |
| `F1 95` | 供应商 ECU 软件版本号 | 变长 | ASCII 字符串 |

## 2. 常见 UDS 负响应码 (NRC) 速查

| NRC (Hex) | 英文名称 | 中文说明与常见原因 |
| :--- | :--- | :--- |
| `10` | generalReject | 一般拒绝 |
| `11` | serviceNotSupported | 服务不支持（当前 ECU 不支持该 SID） |
| `12` | subFunctionNotSupported | 子功能不支持（如 `10` 或 `19` 后的子功能错误） |
| `13` | incorrectMessageLengthOrInvalidFormat | 报文长度或格式错误（检查请求字节数） |
| `22` | conditionsNotCorrect | 条件不满足（如车速不为 0、低压异常或前置条件未满足） |
| `24` | requestSequenceError | 请求序列错误（如未先请求 Seed `27 01` 就发 Key `27 02`） |
| `31` | requestOutOfRange | 请求超出范围（如当前 ECU 不存在该 DID `F1 xx`） |
| `33` | securityAccessDenied | 安全访问拒绝（需先通过 `27` 服务解锁对应安全等级） |
| `35` | invalidKey | 密钥无效（`27` 服务 Key 计算错误） |
| `36` | exceedNumberOfAttempts | 尝试次数超限（安全访问失败次数过多，需等待延迟计时器） |
| `37` | requiredTimeDelayNotExpired | 所需时间延迟未到 |
| `78` | requestCorrectlyReceived-ResponsePending | 响应挂起（ECU 正在处理，等待 P2* 时间内返回最终响应） |
| `7E` | subFunctionNotSupportedInActiveSession | 当前会话下不支持该子功能（通常需先发 `10 03` 进扩展会话） |
| `7F` | serviceNotSupportedInActiveSession | 当前会话下不支持该服务（通常需先发 `10 03` 或 `10 02`） |

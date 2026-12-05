---
name: ecu-hardware-spec
description: >-
  车载总线硬件设备规格与通道能力说明（涵盖 Toomoss 504/505、PEAK PCAN、TOSUN TSMaster TC1016/TC1016P、Vector VN1640A/VN1630A）。
  当用户询问支持哪些硬件设备、各型号支持几路 CAN/CAN-FD/LIN/ELINS 通道、如何选择硬件/配置通道号，或在调用 open_can / open_lin 前需要校验设备通道上限与选型差异时使用此技能。
---

# 车载总线硬件设备规格说明

本技能汇总 `bus-mcp` / `preset_rs` 支持的主流总线硬件型号、通道能力、物理接口及选型差异，供硬件选型、通道参数校验与多通道测试配置参考。

## 1. 设备通道能力速查表

| 厂商 / 后端 (`backend`) | 设备型号 | CAN / CAN-FD 通道 | LIN 通道 | ELINS / 其他总线 | 备注 |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Toomoss** (`"toomoss"`) | **504** (`toomoss_model=504`) | **2 路** (`ch 0~1`) | —（按具体硬件配置） | — | 40 MHz；单 USB 适配器共享各通道 |
| **Toomoss** (`"toomoss"`) | **505** (`toomoss_model=505`) | **2 路** (`ch 0~1`) | **4 路** (`ch 0~3`) | **2 路 ELINS** | 80 MHz；单 USB 适配器共享 CAN/LIN/ELINS |
| **PEAK PCAN** (`"pcan"`) | PCAN 设备 | **2 路** (`ch 0~1`) | **2 路** (`ch 0~1`) | — | Windows 动态加载后端 |
| **TOSUN TSMaster** (`"tsmaster"`) | **TC1016 / TC1016P** | **4 路** (`ch 0~3`) | **2 路** (`ch 0~1`) | — | Windows 动态加载后端 |
| **Vector** (`"vector"`) | **VN1640A** | **0~4 路**（共 4 槽自由组合） | **0~4 路**（共 4 槽自由组合） | 最多 4 路 J1708，或最多 2 路 K-Line / SENT；另含 CH5 I/O | 4 个独立单通道 D-SUB9，无需 Y 型线；Windows 后端 |
| **Vector** (`"vector"`) | **VN1630A**（及 VN1630 log） | **2~4 路**（2 固定 + 0~2 可换） | **0~2 路**（仅可换插槽） | 可换槽支持最多 2 路 J1708 / K-Line；另含 CH5 I/O | 2 个双通道 D-SUB9，满配 4 通道需 Y 型转接线；Windows 后端 |

> **平台与自动探测说明**：
> - `pcan`、`tsmaster`、`vector` 为 Windows 专用运行时加载后端。
> - `toomoss` 占用单个显式打开的 USB 适配器，CAN、LIN、LIN UDS 与 ELINS 共享该适配器会话。
> - Windows 下 `backend="auto"` 默认依次尝试 Toomoss、TSMaster/TC1016、PCAN、Vector/VN1640。

---

## 2. 各厂商硬件详细说明

### 2.1 Toomoss（图莫斯）

- **Toomoss 504 / 505**：均支持 **2 路 CAN / CAN-FD** 通道（通道索引 `0`、`1`）。
- **Toomoss 505**：除 2 路 CAN / CAN-FD 外，额外支持 **4 路 LIN** 通道（通道索引 `0`~`3`）和 **2 路 ELINS** 通道。
- **调用参数要点**：
  - 使用 `open_can` / `open_lin` 时，`backend="toomoss"`，可通过 `toomoss_model` 显式指定 `504`（默认，40 MHz）或 `505`（80 MHz，支持 ELINS 与 4 路 LIN）。

### 2.2 PEAK PCAN

- **通道能力**：支持 **2 路 CAN / CAN-FD** 通道与 **2 路 LIN** 通道。
- **调用参数要点**：`backend="pcan"`，通过 `channel` 指定对应逻辑通道。

### 2.3 TOSUN TSMaster（同星）

- **适用型号**：**TC1016P** / **TC1016**。
- **通道能力**：支持 **4 路 CAN / CAN-FD** 通道与 **2 路 LIN** 通道。
- **调用参数要点**：`backend="tsmaster"`，逻辑通道由应用通道映射至对应物理端口。

### 2.4 Vector（VN1640A / VN1630A）

**Vector VN1640A** 与 **Vector VN1630A**（及 VN1630 log）均总共支持 **4 个总线通道**，核心区别在于固定收发器与插件式收发器（子板 / piggyback）插槽的分配方式。

#### Vector VN1640A

- **CAN / CAN FD**：**0 至 4 个通道**（全部 4 个插槽均支持更换收发器）。
- **LIN**：**0 至 4 个通道**（全部 4 个插槽均支持更换收发器）。
- **硬件配置**：**0 个固定收发器** + **4 个插件式收发器插槽**，可将 CAN、CAN FD 与 LIN 混合配置为任意 4 通道组合。
- **物理接口**：配备 **4 个单通道 D-SUB9 接口**，无需使用 Y 型转接线。
- **其他总线**：最多支持 4 个 J1708 通道，或最多 2 个 K-Line / SENT 通道。

#### Vector VN1630A（及 VN1630 log）

- **CAN / CAN FD**：**2 至 4 个通道**（2 个板载固定通道 + 0 至 2 个可更换通道）。
- **LIN**：**0 至 2 个通道**（仅可通过 2 个可更换收发器插槽实现）。
- **硬件配置**：**2 个内置 CAN FD 收发器**（型号 `1051cap`）+ **2 个插件式收发器插槽**。
- **物理接口**：配备 **2 个双通道 D-SUB9 接口**；若要使用全部 4 个通道，通常需要使用 Y 型转接线（如 CANcable 2Y）。
- **其他总线**：2 个插件式收发器插槽还支持最多 2 个 J1708 或 K-Line 通道。

#### Vector VN1640A / VN1630A 共有规格与选型建议

- **通信速率**：
  - Classical CAN：最高 **2 Mbit/s**
  - CAN FD：最高 **8 Mbit/s**
  - LIN：最高 **330 kbit/s**
- **I/O 通道**：两者均配备独立的第 5 个 D-SUB9 接口（**CH5**），用于模拟和数字 I/O。
- **选型建议**：
  - 需要 **3–4 路 LIN 通道**，或希望使用独立单通道接口、免去 Y 型转接线时，优先选择 **VN1640A**。
  - 常规仅需 **2 路 CAN / CAN FD 通道**，且偏好紧凑型双接口机身时，**VN1630A** 更为合适。

---

## 3. Agent 使用指引

1. **通道数校验**：在帮用户编写多通道测试脚本或调用 `open_can` / `open_lin` 前，先核对目标硬件的通道上限，避免传入越界通道号（例如在 Toomoss 504/505 上请求第 3 路 CAN，或在 VN1630A 上请求第 3 路 LIN）。
2. **明确型号差异**：
   - 使用 Toomoss 涉及 ELINS 或 3~4 路 LIN 时，确认硬件为 **505** 并传入 `toomoss_model=505`。
   - 使用 Vector 时，提醒用户实际可用 CAN/LIN 通道数取决于插槽内安装的收发器子板（CANpiggy / LINpiggy）配置；VN1630A 使用第 3、4 通道时需确认已接 Y 型转接线。
3. **选型问答**：当用户询问“需要 X 路 CAN + Y 路 LIN 选什么盒子”时，直接对照上表给出满足通道需求的最优型号与接线注意事项。

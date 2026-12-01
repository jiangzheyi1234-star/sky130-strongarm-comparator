# StrongARM 比较器版图交接

**仿真与提取基线 `d6c5376` · SKY130A · 单元 `strongarm` · 版图 `refined`**

## 单元与互连

- **外接尺寸** 24.100 × 21.395 µm（.mag 几何包络）。绘制网格 5 nm，布线列中心距 2.00 µm。端口顺序为 `inp inn clk outp outn vdd vss`，内部探针为 `dinp dinn tail`。
- **器件尺寸 W/L（µm）** 输入 NMOS 对 6.40/0.33，尾 NMOS 1.72/0.15，再生 NMOS 对 0.98/0.15，再生 PMOS 对及四只预充 PMOS 均为 0.42/0.15。PMOS 共用 N 阱，两个阱接触接 VDD。NMOS 体端经两侧与输入对附近的衬底接触接 VSS。
- **差分和时钟** 对管镜像放置，输出用 M3 镜像半主干和 M3/M1 分层跨接，缩短 DIN、OUT 与尾节点的局部支路。CLK 走 M4，分支下接尾管栅与四个预充栅。CLK 低时四节点预充，评估时 `INP > INN` 对应 `OUTP` 高、`OUTN` 低。

## 耦合与对称性复核

| PEX 直接互电容（fF） | 本版提取值 | 绝对差 |
| --- | ---: | ---: |
| `CLK→OUTP` / `CLK→OUTN` | 0.19231 / 0.26319 | 0.07088 |
| `DINP→OUTN` / `DINN→OUTP` | 0.49143 / 0.49144 | 0.00001 |

将分布式 RC 子节点按逻辑网归并并求和。**建议复核触发值**为上表两种差值分别大于 **0.08 fF** 和 **0.01 fF**。触发后查对应跨接层、过孔及支路 R/C，再用双极性波形确认影响。

## 复跑与验收

| 关口 | 已归档的本版结果 | 修改后的复核要求 |
| --- | --- | --- |
| DRC / GDS | Magic `drc(full)` 源版图与独立 GDS 回读各 0 违规 | 重跑源版图与 GDS 回读，两次均为 0 |
| LVS / PEX | Netgen 唯一匹配 11 管、10 网、7 端口。PEX 有 165 R、120 个非零 C | 核对器件、W/L、体端及端口，再从同一候选提取分布式 R、对地 C 和耦合 C |
| PVT | 后仿 54/54 通过，最高延迟 763.34 ps，最高能量 247.35 fJ | 同尺寸前后仿使用同一激励。全部工况须正确复位及判决，延迟 ≤1.2 ns、核心能量 ≤250 fJ |
| 失配 | 原 32 个 seed 误判 1/64，历史 64 个误判 5/128，冻结后独立 64 个误判 2/128 | 建议逐 seed、逐极性对照原批及历史批。新增误判、复位失败或超限时复审。冻结 PEX 后测新 seed |

矩阵采用 TT/SS/FF、1.62/1.80/1.89 V、−40/27/85 °C 和 ±10 mV。统一共模 0.95 V、50 MHz、100 ps 时钟边沿、每侧 20 fF。延迟取 CLK 50% 至低输出 50%，能量取核心供电整周期积分。

[版图 GDS](../physical-evidence/strongarm.gds) · [同尺寸网表](../../spice/strongarm_refined.sp) · [RC 网表](../physical-evidence/strongarm.pex.spice) · [物理报告](../physical-evidence/physical.json) · [PVT 与失配证据](../post-layout/comparison.json) · [复跑命令](../../physical/verify/README.md)

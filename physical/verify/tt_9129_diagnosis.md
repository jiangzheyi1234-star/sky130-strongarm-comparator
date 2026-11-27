# TT 失配点 9129 的能量定位

使用 ngspice 47 和冻结的 SKY130A `tt_mm` 模型。激励保持 TT、1.80 V、27 °C、0.95 V 共模、50 MHz 和每侧 20 fF。起始版 balanced 对 seed 9129 的 +10 mV 判决正确，周期能量为 266.72 fJ。将相同的 seed 改施 −10 mV，能量为 206.92 fJ。

| 起始版同一 seed | 评估段 (fJ) | 预充段 (fJ) | 周期能量 (fJ) | 判决 |
| --- | ---: | ---: | ---: | --- |
| −10 mV | 48.06 | 158.86 | 206.92 | 正确 |
| +10 mV | 107.83 | 158.89 | 266.72 | 正确 |

以 CLK 半电源电压处的下降沿分隔评估和预充。相对评估起点的 2～4 ns，+10 mV 的供电积分为 53.85 fJ，−10 mV 为 0.16 fJ。+10 mV 在 CLK 过半后 100 ps 的两侧输入漏端电压只差约 4 mV。在 1.5 ns 时，OUTP 和 OUTN 分别为 0.835 V 和 0.775 V，仍处于中间电平。

在实际 PEX 的再生 PMOS 电源端串接 0 V 电流探针，复测得到 266.72167 fJ，和原始波形相差约 0.00069 fJ。该点的评估段经再生 PMOS XPL、XPR 从电源送出的能量分别为 27.04、66.83 fJ。两者在 2～4 ns 的供电贡献为 4.05、51.02 fJ。短时差分建立不足，使再生支路在中间电平附近重叠导通的时间拉长。

## 隔离与尺寸试验

保留起始版的寄生 R/C、器件顺序、原 seed 和激励。在 ngspice 会话内将指定两管的 VTH0、TOXE、VOFF、U0 分别取均值，并回读核对其余器件的实采参数。

| 单项参数实验 | +10 mV 能量 (fJ) | 判决 |
| --- | ---: | --- |
| 原始模型 | 266.72 | 正确 |
| 均衡输入对 | 213.32 | 正确 |
| 均衡再生 PMOS 对 | 232.42 | 正确 |
| 均衡再生 NMOS 对 | 251.57 | 正确 |
| 均衡内部预充对 | 248.52 | 误判 |
| 均衡输出预充对 | 279.42 | 误判 |

在另一组诊断中，仅在起始 PEX 的器件语句里调整 W，保留实际 R/C 和源漏扩散参数，使用完整的随机失配模型。SS 高温条件为 1.62 V、85 °C、+10 mV。

| 诊断网表改动 | TT 9129 +10 mV (fJ) | 判决 | SS 高温延迟 (ps) |
| --- | ---: | --- | ---: |
| 原始尺寸 | 266.72 | 正确 | 798.59 |
| 尾管 W 从 1.50 到 1.64 µm | 253.14 | 正确 | 769.26 |
| NMOS 再生对 W 从 0.96 到 1.04 µm | 237.94 | 正确 | 787.61 |
| PMOS 再生对 W 从 0.42 到 0.44 µm | 263.18 | 误判 | 799.04 |

输入对失配改变了早期差分，再生支路贡献了主要额外供电能量。尾管与 NMOS 再生对的扰动分别为速度和评估能量提供了优化方向。正式设计的测量取自实际布局重新提取后的网表。

## 入选版寄生网表复核

在入选版的实际 PEX 上加同样的电流探针，9129 的 +10 mV 判决正确，评估能量由 107.84 fJ 降至 75.49 fJ，预充能量由 158.89 fJ 变为 159.43 fJ，周期总能量为 234.92 fJ。CLK 上升后 2～4 ns，经 XPL 和 XPR 输送的合计能量由 55.07 fJ 降至 6.07 fJ。到 1.5 ns，OUTP/OUTN 由 0.835/0.775 V 变为 1.275/0.116 V。SS、1.62 V、85 °C、+10 mV 下，从 CLK 过半到 OUTN 降至 80% VDD 的时间由 453.66 ps 缩短到 423.39 ps，从 80% VDD 到 50% VDD 的时间由 344.92 ps 缩短到 339.95 ps。

[起始版 +10 mV 波形（封存版本）](https://github.com/jiangzheyi1234-star/sky130-strongarm-comparator/blob/a1b7b042337be525f5a11abe2c7baaf61bacc41c/docs/post-layout/holdout/runs/current-9129/positive.dat.gz) · [本轮优化前波形](../../docs/post-layout/retest/runs/previous-9129/positive.dat.gz) · [本轮优化后波形](../../docs/post-layout/retest/runs/current-9129/positive.dat.gz)

[优化前日志](../../docs/post-layout/retest/runs/previous-9129/simulation.log) · [优化前激励](../../docs/post-layout/retest/runs/previous-9129/bench.sp) · [优化后日志](../../docs/post-layout/retest/runs/current-9129/simulation.log) · [优化后激励](../../docs/post-layout/retest/runs/current-9129/bench.sp)

## 复跑

在项目根目录运行下面的命令，可以获得两种输入极性的能量、PMOS 供电探针波形和三组仅改 W 的 TT 复测。输出目录每次取新名。

```powershell
python physical/verify/tt_9129_diagnosis.py --physical docs/physical-evidence/initial --models .tools/sky130-comparator.lib.spice --ngspice .tools/Spice64/bin/ngspice_con.exe --out results/tt-9129-replay
```

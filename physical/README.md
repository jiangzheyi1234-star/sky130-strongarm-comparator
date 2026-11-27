# 版图验证与后仿真

比较器单元沿用 11 管 StrongARM 拓扑。先调整器件宽度与时钟布线解决 FF 能量超限，再恢复 SS 工况的判决速度。版图从坐标定义生成可编辑 Magic 文件和 SVG，GDS 由 Magic 导出。器件、引脚、衬底和阱接触见[版图说明](layout/README.md)。

| 阶段 | 工具与记录 |
| --- | --- |
| DRC | 用 SKY130A Magic `drc(full)` 检查版图，保存违规数和原始规则报告 |
| LVS | 从版图提取连线与 MOS 参数，用 Netgen 和同尺寸的 SPICE 原理图核对器件、网络和引脚 |
| 寄生提取 | 用 Magic `extresist` 与 `ext2spice` 导出分布式 R、对地与耦合 C，保留 MOS 扩散面积和周长 |
| 前后仿真 | 用同一 ngspice、同一工艺角、温度、电源、时钟、输入差分、共模和输出负载分开运行两版网表 |

后仿真和前仿真使用同一评估周期与提取口径。延迟从 CLK 50% 到预期低输出 50%，核心能量用一次完整周期内的核心供电功率积分。工作台在共用的 CLK 相对时间轴上叠加两个波形，显示原始结果及实测差值。结果覆盖相同激励下的原理图仿真和该版图的 RC 后仿真。

## FF 能量定位与优化

紧凑版先缩小源漏扩散面积，将 TT 两极性的能量降至 250 fJ 内。FF 两点仍超限。将紧凑版供电波形以 CLK 50% 下降沿为界积分，得到正、负输入评估能量 109.29 / 158.51 fJ，预充能量 157.22 / 158.68 fJ。极性差 50.68 fJ 中有 49.22 fJ 来自评估阶段。根据提取网表，时钟对两个输出的直接耦合不平衡。用于定位的单因素仿真中，仅移除时钟到输出的显式寄生互电容，负输入能量便降至约 278.24 fJ，表明该路径是重要因素。 [该轮分段积分数据](https://github.com/jiangzheyi1234-star/sky130-strongarm-comparator/blob/769c2056743fb474ee47a563f69304b5316fec2d/docs/physical-evidence/energy-breakdown.json)

实际版图将时钟干线移至 Metal4，在各支路接入栅极，布线列中心距缩至 2.00 µm。CLK 对 OUTP、OUTN 的直接提取耦合由 0.96582 / 0.42975 fF 变为 0.36767 / 0.31060 fF。保留器件沟道长度并重新选取输入对、尾管、再生对和预充管的宽度，以降低充放电能量。复查 Magic 全规则 DRC、Netgen LVS 和分布式 RC 提取。优化后 165 个电阻和 117 个非零电容参与后仿真。

对照使用 ngspice 42 和同一锁定的 SKY130A 1.8 V MOS 模型。各点使用 ±10 mV 差分、0.95 V 共模、50 MHz 时钟、100 ps 时钟边沿和每侧 20 fF 负载。下表各格依次对应正、负输入。

| 工况 | 优化前能量 (fJ) | 优化后能量 (fJ) | 优化前延迟 (ps) | 优化后延迟 (ps) |
| --- | ---: | ---: | ---: | ---: |
| TT · 1.80 V · 27 °C | 227.85 / 248.01 | 187.81 / 195.60 | 415.52 / 480.06 | 538.05 / 573.04 |
| SS · 1.62 V · −40 °C | 178.91 / 188.87 | 146.13 / 150.37 | 619.11 / 739.85 | 879.02 / 945.28 |
| FF · 1.89 V · 85 °C | 266.51 / 317.20 | 219.74 / 235.46 | 315.34 / 398.26 | 389.03 / 419.04 |

节能版六点均正确判决并满足 250 fJ、1.2 ns 门限。最接近能量上限的是 FF 负输入，余量 14.54 fJ。其代价是 SS 负输入延迟从 739.85 ps 增至 945.28 ps。 [节能版配对数据](https://github.com/jiangzheyi1234-star/sky130-strongarm-comparator/blob/a0ddde28aa7d481814ac95c2b89ce8d577e77ed3/docs/physical-evidence/initial/physical.json) · [紧凑版配对数据](https://github.com/jiangzheyi1234-star/sky130-strongarm-comparator/blob/769c2056743fb474ee47a563f69304b5316fec2d/docs/physical-evidence/initial/physical.json)

## SS 延迟定位与优化

按 CLK 上升穿过半电源电平对齐 SS 负输入波形。节能版的 OUTP 到达 80% VDD 用了 483.70 ps，从 80% 降至 50% 又用了 461.58 ps。紧凑版在同一测量中的两段分别是 383.05 ps 和 356.81 ps。内部节点探针复跑显示，节能版尾管的局部时钟过半反而更早，输入对漏端初始差分建立时间接近。增量主要出现在进一步放电和再生阶段。固定寄生网表的诊断扫参也表明，增加输入对宽度比单独增加尾管宽度或降低输出布线电阻更能恢复判决速度。

时序版将两只输入管从 2.80 µm / 0.18 µm 改为 3.80 µm / 0.15 µm，尾管从 2.35 µm 缩至 2.15 µm，保留 Metal4 时钟布线和剩余管子的尺寸。较强的输入放电恢复 SS 速度，较小的尾管在 FF 留出能量余量。选中的实际版图在 SS 负输入达到 738.75 ps，与紧凑版相差约 1.10 ps。两段时间分别恢复到 391.32 ps 和 347.44 ps。 [原始波形分段测量](https://github.com/jiangzheyi1234-star/sky130-strongarm-comparator/blob/a0ddde28aa7d481814ac95c2b89ce8d577e77ed3/docs/physical-evidence/energy-breakdown.json)

| 工况 | 节能版延迟 (ps) | 时序版延迟 (ps) | 节能版能量 (fJ) | 时序版能量 (fJ) |
| --- | ---: | ---: | ---: | ---: |
| TT · 1.80 V · 27 °C | 538.05 / 573.04 | 443.67 / 475.11 | 187.81 / 195.60 | 193.88 / 201.43 |
| SS · 1.62 V · −40 °C | 879.02 / 945.28 | 681.64 / 738.75 | 146.13 / 150.37 | 151.92 / 156.40 |
| FF · 1.89 V · 85 °C | 389.03 / 419.04 | 333.57 / 359.49 | 219.74 / 235.46 | 224.20 / 238.35 |

时序版的源版图及独立 GDS 回读均为 0 处 DRC 违规，LVS 唯一匹配 11 管、10 个网络与 7 个端口，重新提取 165 个电阻、119 个非零电容。六组代表工况沿用相同激励和门限，FF 最小能量余量为 11.65 fJ。 [时序版代表工况](https://github.com/jiangzheyi1234-star/sky130-strongarm-comparator/blob/a0ddde28aa7d481814ac95c2b89ce8d577e77ed3/docs/physical-evidence/physical.json)

## ±10 mV 失配定位与优化

按 2AMLogic 的方法，用关闭失配的二分结果量化系统偏移，再将同尺寸、同 seed 的原理图和 RC 后仿配对。时序版的 15 次误判中，有 14 次在同尺寸原理图里已经出现。寄生使 32 个样本的平均阈值再偏负 3.42 mV，关闭失配时的后仿阈值约 −3.20 mV。2AMLogic 的静态预放器在其报告中约消耗 95 µW，按本项目 20 ns 周期折算约 1900 fJ。这里在原 11 管拓扑上重选尺寸来守住每次判决 250 fJ 的限制。 [2AMLogic 失调法及功耗报告](https://github.com/2AMLogic/sky130-comparator/blob/main/sim/characterization-report.md)

方向验证分两步。在原器件尺寸上试做镜像输出布线和较短的差分支路，关闭失配后的 TT 阈值从约 −3.20 mV 收窄到 0～+0.5 mV，32 个种子的固定输入误判由 15 次降到 12 次。在输入对面积更大的候选上继续调整尾管、再生管和预充管，并按原来的 FF 能量和 SS 延迟实际复验。

第一轮把输入对单管 W/L 从 3.80/0.15 µm 调整到 5.30/0.22 µm，几何栅面积约翻倍。尾管宽度从 2.15 调至 1.95 µm，再生 NMOS 从 1.20 调至 1.10 µm，再生 PMOS 和预充 PMOS 均为 0.42 µm。相应移动两侧输入管和再生 PMOS，保留 2.00 µm 列间距和 Metal4 时钟通道。相同条件下 SS 负输入为 728.78 ps，FF 的正、负输入分别为 231.61、242.85 fJ。 [第一轮代表工况](https://github.com/jiangzheyi1234-star/sky130-strongarm-comparator/blob/75b8a8f2ac453e853511b4bdb5cc746c1e2e6cd4/docs/physical-evidence/physical.json) · [全工况与失配复跑](verify/README.md#最终版全工况与失配复跑)

第一轮版图重跑 DRC、LVS 与 PEX，源版图与 GDS 回读均为 0 违规，LVS 匹配 11 管、10 个网络及 7 个端口，PEX 含 165 个电阻和 119 个非零电容。同尺寸原理图与 RC 均通过全部 54 组 PVT。全矩阵中最慢为 SS、1.62 V、85 °C 的负输入 761.09 ps，代表 SS 低温点为 728.78 ps。

关闭失配后，第一轮 RC 的标称阈值由 −3.20 mV 变为 −2.73 mV。32 个局部失配样本的失调样本标准差由 10.85 降到 8.04 mV，均值由 −5.13 变为 −2.79 mV。按原 seed 与极性逐点核对，时序版出错的 15 次中有 14 次恢复，另有 2 次新误判。3 次剩余误判均发生于 −10 mV，seed 为 3421、3423、3430。最负阈值约 −28.12 mV，低于时序版的 −23.25 mV。 [第一轮逐 Seed 数据](https://github.com/jiangzheyi1234-star/sky130-strongarm-comparator/blob/75b8a8f2ac453e853511b4bdb5cc746c1e2e6cd4/docs/post-layout/comparison.json)

## 第二轮尺寸与布线筛选

对第一轮的三条错例保留原 RC、器件实例及 seed，仅在诊断副本的 ngspice 会话中分别均衡输入差分对、再生 NMOS 对和 DIN 预充对的 BSIM 失配参数。均衡输入对使三条均恢复。另两组单独均衡仍误判。由此在实际版图上重新扫描输入管 W/L，同时改变输入接触位置、源漏扩散、输出跨接与尾管宽度。 [失配隔离实验](verify/input_mismatch_diagnosis.md)

在 W/L 5.30/0.22 µm 上，镜像输出主干缩小了 DIN→OUT 的耦合差，关闭失配的标称翻转阈值由约 −2.73 mV 收窄到 0～+0.5 mV。进一步放大到 W/L 6.80/0.32 µm 虽可实现零 DRC 与 LVS 匹配，FF 两极性能量超过 250 fJ。较小的 5.70/0.26 µm 候选在原错例子集恢复三次，但完整原 seed 检查又观察到新误判。正式筛选以全部原 seed 的双极性结果和实际提取后的能量、延迟联合决定。独立 seed 的结果在版图冻结后生成。

| W/L 与尾管 W（µm） | 实际提取后的 SS −10 mV (ps) | FF ±10 mV (fJ) | 原 seed ±10 mV 误判 |
| --- | ---: | ---: | ---: |
| 5.30/0.22，1.95，第一轮版图 | 728.78 | 231.61 / 242.85 | 3/64 |
| 5.80/0.28，1.95，镜像输出 | 675.05 | 236.75 / 237.32 | 4/64 |
| 6.60/0.30，1.40，镜像输出 | 742.68 | 243.55 / 244.10 | 2/64 |
| 6.60/0.30，1.60，镜像输出 | 701.28 | 244.74 / 245.31 | 1/64 |
| 6.80/0.32，1.50，镜像输出 | 715.08 | 248.95 / 249.50 | 1/64 |
| **6.60/0.30，1.50，镜像输出** | **720.02** | **244.17 / 244.72** | **1/64** |

入选版采用镜像输出半主干与分层跨接，并缩短内部差分接触支路。输入对单管栅极面积从 1.166 增至 1.980 µm²，尾管缩至 1.50 µm，再生 NMOS 为 0.96 µm。它恢复原三条 −10 mV 错例，在 seed 3417 的 +10 mV 测量新增一次误判。与其他同为 1/64 次误判的候选相比，入选版兼顾了更接近 740 ps 的 SS 延迟和至少 5.28 fJ 的 FF 能量余量。

两版 RC 采用原 32 个 seed 配对比较，误判由 3/64 降至 1/64。冻结 PEX 后，用独立 64 个 seed 再比较，误判由 11/128 降至 6/128。54 组 PVT 后仿全部达标，最慢点移到 SS、1.62 V、85 °C、+10 mV，为 798.59 ps。源版图和 GDS 回读均为 0 处 DRC 违规，LVS 匹配，PEX 为 165R/120C。 [第二轮封存数据](https://github.com/jiangzheyi1234-star/sky130-strongarm-comparator/blob/a1b7b042337be525f5a11abe2c7baaf61bacc41c/docs/post-layout/comparison.json)

## 第三轮再生能量与高温时序

Seed 9129 在 TT 的 +10 mV 试验中判决正确，能量为 266.72 fJ。用原波形按时钟下降沿拆分供电积分，并在诊断副本中用 0 V 探针查看再生 PMOS 支路。两个输出在约 0.8 V 附近短暂停留，评估阶段额外耗能。用原种子、原激励和重新提取的布局筛选了尾电流、再生管和输出跨接。 [TT 能耗定位](verify/tt_9129_diagnosis.md)

| 实际 PEX 筛选（尺寸单位 µm） | TT 9129 +10 mV (fJ) | SS 高温两极性最慢 (ps) | FF 两极性最高 (fJ) | 历史 64 个 seed 误判 | 历史批次能量超限 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 输入 6.60/0.30，尾管 1.64，再生 NMOS 1.04、PMOS 0.44 | 238.31 | 758.59 | 246.60 | 9/128 | 0 |
| 输入 6.60/0.32，尾管 1.70，再生 NMOS 0.98 | 237.18 | 759.08 | 247.82 | 5/128 | 1 |
| 输入 6.40/0.33，尾管 1.68，再生 NMOS 0.98 | 234.87 | 770.03 | 247.15 | 5/128 | 0 |
| **输入 6.40/0.33，尾管 1.72，再生 NMOS 0.98** | **234.92** | **763.33** | **247.33** | **5/128** | **0** |

将输入对单管的几何栅面积从 1.980 增至 2.112 µm²，并增宽尾管，保留原来的差分输出跨接层次。入选版在历史批次恢复了 seed 9133 的 −10 mV 判决，其余五条误判保留。锁定 PEX 后另用 64 个新 seed 测试。 [历史批次、能量与波形](https://jiangzheyi1234-star.github.io/sky130-strongarm-comparator/#retest) · [新样本测试](https://jiangzheyi1234-star.github.io/sky130-strongarm-comparator/#holdout)

## 复跑方法

先按[版图工具链](toolchain/README.md)准备 Magic、Netgen 和 SKY130A，再按[前仿真复跑说明](../README.md#复跑)准备同一模型选择器。在 Ubuntu 或 WSL 的项目根目录执行以下命令。输出目录每次取新名。

```bash
python3 physical/verify/run_physical.py \
  --pdk .tools/physical/pdk/sky130A \
  --magic .tools/physical/bin/magic \
  --netgen .tools/physical/bin/netgen \
  --ngspice .tools/physical/bin/ngspice \
  --models .tools/sky130-comparator.lib.spice \
  --layout physical/layout/strongarm.mag \
  --out results/layout-replay --extended
```

当批次归档完成但其中存在性能超限时，脚本返回 `3`，可继续使用该批的 `physical.json`、日志和波形生成报告。用同一套本地前仿真完整证据生成对照页面。

```bash
python3 py/publish_evidence.py results/verified --docs results/physical-site --crosscheck results/measure-crosscheck
python3 physical/verify/energy_breakdown.py docs/physical-evidence/initial results/layout-replay --out results/layout-comparison.json
python3 py/publish_physical.py results/layout-replay --docs results/physical-site \
  --baseline docs/physical-evidence/initial --energy-breakdown results/layout-comparison.json --focus ss-n
```

已有相同模型的上版批次时，可按上述命令重建优化前后的对照。`docs/physical-evidence/initial` 保存第二轮的 `balanced` 基线。单独发布一次物理验证时，省略基线和分段数据参数。

[在线版图与后仿真](https://jiangzheyi1234-star.github.io/sky130-strongarm-comparator/#physical) · [Magic 电阻提取说明](http://opencircuitdesign.com/magic/commandref/extresist.html) · [Open PDKs SKY130 工艺支持](https://github.com/fossi-foundation/open-pdks/tree/main/sky130)

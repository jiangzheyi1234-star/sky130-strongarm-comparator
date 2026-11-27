# 版图验证与后仿真

比较器单元沿用 11 管 StrongARM 拓扑，在 FF 能量优化中调整了器件宽度和布线。版图从坐标定义生成可编辑 Magic 文件和 SVG，GDS 由 Magic 导出。器件、引脚、衬底和阱接触见[版图说明](layout/README.md)。

| 阶段 | 工具与记录 |
| --- | --- |
| DRC | 用 SKY130A Magic `drc(full)` 检查版图，保存违规数和原始规则报告 |
| LVS | 从版图提取连线与 MOS 参数，用 Netgen 和同尺寸的 SPICE 原理图核对器件、网络和引脚 |
| 寄生提取 | 用 Magic `extresist` 与 `ext2spice` 导出分布式 R、对地与耦合 C，保留 MOS 扩散面积和周长 |
| 前后仿真 | 用同一 ngspice、同一工艺角、温度、电源、时钟、输入差分、共模和输出负载分开运行两版网表 |

后仿真和前仿真使用同一评估周期与提取口径。延迟从 CLK 50% 到预期低输出 50%，核心能量用一次完整周期内的核心供电功率积分。工作台在共用的 CLK 相对时间轴上叠加两个波形，显示原始结果及实测差值。结果覆盖相同激励下的原理图仿真和该版图的 RC 后仿真。

## FF 能量定位与优化

上版先缩小源漏扩散面积，将 TT 两极性的能量降至 250 fJ 内。FF 两点仍超限。将上版供电波形以 CLK 50% 下降沿为界积分，得到正、负输入评估能量 109.29 / 158.51 fJ，预充能量 157.22 / 158.68 fJ。极性差 50.68 fJ 中有 49.22 fJ 来自评估阶段。根据提取网表，时钟对两个输出的直接耦合不平衡。用于定位的单因素仿真中，仅移除时钟到输出的显式寄生互电容，负输入能量便降至约 278.24 fJ，表明该路径是重要因素。 [分段积分数据](../docs/physical-evidence/energy-breakdown.json)

实际版图将时钟干线移至 Metal4，在各支路接入栅极，布线列中心距缩至 2.00 µm。CLK 对 OUTP、OUTN 的直接提取耦合由 0.96582 / 0.42975 fF 变为 0.36767 / 0.31060 fF。保留器件沟道长度并重新选取输入对、尾管、再生对和预充管的宽度，以降低充放电能量。复查 Magic 全规则 DRC、Netgen LVS 和分布式 RC 提取。优化后 165 个电阻和 117 个非零电容参与后仿真。

对照使用 ngspice 42 和同一锁定的 SKY130A 1.8 V MOS 模型。各点使用 ±10 mV 差分、0.95 V 共模、50 MHz 时钟、100 ps 时钟边沿和每侧 20 fF 负载。下表各格依次对应正、负输入。

| 工况 | 优化前能量 (fJ) | 优化后能量 (fJ) | 优化前延迟 (ps) | 优化后延迟 (ps) |
| --- | ---: | ---: | ---: | ---: |
| TT · 1.80 V · 27 °C | 227.85 / 248.01 | 187.81 / 195.60 | 415.52 / 480.06 | 538.05 / 573.04 |
| SS · 1.62 V · −40 °C | 178.91 / 188.87 | 146.13 / 150.37 | 619.11 / 739.85 | 879.02 / 945.28 |
| FF · 1.89 V · 85 °C | 266.51 / 317.20 | 219.74 / 235.46 | 315.34 / 398.26 | 389.03 / 419.04 |

优化后六点均正确判决并满足 250 fJ、1.2 ns 门限。最接近能量上限的是 FF 负输入，余量 14.54 fJ。最接近延迟上限的是 SS 负输入，余量 254.72 ps。优化版的验证范围是上述六点。原理图阶段的 54 点 PVT 和 32 个失配样本对应先前选型。 [优化后配对数据](../docs/physical-evidence/physical.json) · [优化前紧凑版配对数据](../docs/physical-evidence/initial/physical.json)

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
python3 physical/verify/energy_breakdown.py results/physical_compact results/layout-replay --out results/ff-energy.json
python3 py/publish_physical.py results/layout-replay --docs results/physical-site \
  --baseline results/physical_compact --energy-breakdown results/ff-energy.json
```

已有相同模型的旧版紧凑布局批次时，可按上述两条命令重建优化前后的对照。从公开版本重建页面时，可将 `docs/physical-evidence/initial` 作为旧版证据目录。单独发布一次物理验证时，省略基线和分段数据参数。

[在线版图与后仿真](https://jiangzheyi1234-star.github.io/sky130-strongarm-comparator/#physical) · [Magic 电阻提取说明](http://opencircuitdesign.com/magic/commandref/extresist.html) · [Open PDKs SKY130 工艺支持](https://github.com/fossi-foundation/open-pdks/tree/main/sky130)

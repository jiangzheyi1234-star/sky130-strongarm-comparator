# 版图验证与后仿真

比较器单元使用前仿真选定的 11 管 StrongARM 拓扑与尺寸。版图从同一坐标定义生成可编辑 Magic 文件和 SVG，GDS 由 Magic 导出。器件、引脚、衬底和阱接触、布线层及初版 DRC 修正见[版图说明](layout/README.md)。

| 阶段 | 工具与记录 |
| --- | --- |
| DRC | 用 SKY130A Magic `drc(full)` 检查版图，保存违规数和原始规则报告 |
| LVS | 从版图提取连线与 MOS 参数，用 Netgen 和同尺寸的 SPICE 原理图核对器件、网络和引脚 |
| 寄生提取 | 用 Magic `extresist` 与 `ext2spice` 导出分布式 R、对地与耦合 C，保留 MOS 扩散面积和周长 |
| 前后仿真 | 用同一 ngspice、同一工艺角、温度、电源、时钟、输入差分、共模和输出负载分开运行两版网表 |

后仿真和前仿真使用同一评估周期与提取口径。延迟从 CLK 50% 到预期低输出 50%，核心能量用一次完整周期内的核心供电功率积分。工作台在共用的 CLK 相对时间轴上叠加两个波形，显示原始结果及实测差值。结果覆盖相同激励下的原理图仿真和该版图的 RC 后仿真。

## 结果与扩散面积调整

比较使用 ngspice 42 和同一锁定的 SKY130A 1.8 V MOS 模型。所有配对使用 ±10 mV 差分、0.95 V 共模、50 MHz 时钟及每侧 20 fF 负载。下面各指标按正输入 / 负输入给数。

| 工况 | 前仿真延迟 ps | 紧凑版后仿真延迟 ps | 初版后仿真能量 fJ | 紧凑版后仿真能量 fJ |
| --- | ---: | ---: | ---: | ---: |
| TT · 1.80 V · 27 °C | 234.43 / 234.43 | 415.52 / 480.06 | 269.84 / 287.20 | 227.85 / 248.01 |
| SS · 1.62 V · −40 °C | 365.31 / 365.31 | 619.11 / 739.85 | 214.94 / 224.68 | 178.91 / 188.87 |
| FF · 1.89 V · 85 °C | 180.88 / 180.88 | 315.34 / 398.26 | 307.50 / 347.91 | 266.51 / 317.20 |

初版的 TT 两个方向都超过 250 fJ 目标。紧凑版将输入管单侧源漏扩散面积由 4.16 µm² 减至 1.44 µm²，并用局部互连扇出衔接原布线列，保持 W/L 与电路拓扑。紧凑版的 DRC 为 0 处违规，LVS 唯一匹配 11 个器件与 10 个网络。提取网表保留 165 个电阻和 120 个非零电容。

紧凑版 6 个工况均产生正确的满摆幅判决，延迟满足 1.2 ns 目标。TT 与 SS 共 4 组同时满足能量目标，FF 两组仍超出 250 fJ。报告保留初版与紧凑版的原始波形、SPICE deck、提取网表和结果。[紧凑版配对数据](../docs/physical-evidence/physical.json) · [初版配对数据](../docs/physical-evidence/initial/physical.json)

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
python3 py/publish_physical.py results/layout-replay --docs results/physical-site
```

[在线版图与后仿真](https://jiangzheyi1234-star.github.io/sky130-strongarm-comparator/#physical) · [Magic 电阻提取说明](http://opencircuitdesign.com/magic/commandref/extresist.html) · [Open PDKs SKY130 工艺支持](https://github.com/fossi-foundation/open-pdks/tree/main/sky130)

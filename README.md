# SKY130 StrongARM 动态比较器

面向采样接口的 1.8 V 全差分时钟比较器。项目从晶体管拓扑和尺寸设计出发，用 SKY130A 的 1.8 V MOS 模型及 ngspice 建立仿真，再从原始波形提取传播延迟、每次判决能量、平均功耗和输入等效判决阈值。

- [在线仿真报告](https://jiangzheyi1234-star.github.io/sky130-strongarm-comparator/) 可选择波形、查看 PVT 结果、比较尺寸并查看失配分布。克隆后也可离线打开 `docs/index.html`。
- [版图与后仿真](https://jiangzheyi1234-star.github.io/sky130-strongarm-comparator/#physical) 可查看 GDS、DRC/LVS、RC 网表和共用时间轴的前后仿真波形。
- [最终版 PVT 与失配](https://jiangzheyi1234-star.github.io/sky130-strongarm-comparator/#post-layout) 对照两版实际 RC 后仿、查看同尺寸原理图及筛选具体工况与 seed。
- [电路与测量说明](docs/design.md) 说明拓扑、工作阶段、尺寸选择和测量定义。
- [晶体管级原理图](docs/strongarm-schematic.svg) 和 [SPICE 网表](spice/strongarm.sp) 对应 11 只 MOS 的各端子连接。
- [锁定工具链](toolchain.lock.json) 记录 ngspice、open_pdks 版本、下载源和 SHA-256。

## 原理图级表征

| 指标 | 结果 |
| --- | --- |
| 工艺角、温度与电源组合 | 54/54 个晶体管级 PVT 测点满足判决、延迟和能量要求 |
| 标称传播延迟 | 807.49 → 234.40 ps，输入管 W 由 1.0 改为 4.0 µm，尾管 W 由 1.5 改为 4.5 µm |
| 标称核心能量与功耗 | 148.33 fJ/次判决，50 MHz 下约 7.42 µW |
| PVT 最慢有效判决 | 365.26 ps，SS、1.62 V、−40 °C |
| 局部失配输入阈值 | `tt_mm` 32 个固定 seed，样本均值 −1.33 mV，样本标准差 10.04 mV |

标称数据使用 TT、1.8 V、27 °C、0.95 V 共模、±10 mV 输入差分及每侧 20 fF 负载。这批尺寸扫描、54 点 PVT 和局部失配数据对应初始原理图的选型。下节的节能版包含独立的版图和配对仿真。 [PVT 数据](docs/evidence/pvt.csv) · [失配数据](docs/evidence/monte_carlo.csv)

## 版图与后仿真

在 FF 角，先对核心供电功率按时钟阶段积分。旧版两种输入极性的能量相差 50.68 fJ，其中 49.22 fJ 出现在评估阶段。将时钟干线移至 Metal4、收紧布线列间距并重新选取 MOS 宽度后，FF 后仿真能量由 **266.51 / 317.20 fJ** 降至 **219.74 / 235.46 fJ**。

节能版的 SS 负输入延迟上升到 945.28 ps。时序版将其恢复到 738.75 ps，随后用同尺寸、同 seed 的原理图和后仿区分随机失配和版图偏移。在原有 250 fJ 能量门限内，加大输入对的面积并调整尾管、再生管与预充管。SS 负输入延迟为 **728.78 ps**，FF 正、负输入能量为 **231.61 / 242.85 fJ**。

最终版源版图与 GDS 回读均通过全规则 DRC，违规数为 **0**。Netgen LVS 唯一匹配 **11 个器件、10 个网络、7 个端口**，分布式寄生网表含 **165 个电阻、119 个非零电容**。 [最终版 SPICE 网表](spice/strongarm_robust.sp) · [版图流程与复跑](physical/README.md)

## 最终版全工况复跑

工艺角 TT、SS、FF 与三个电源、三个温度及正负 10 mV 做全组合，**54/54 组 PVT** 均正确判决并满足门限。最慢点为 SS、1.62 V、85 °C、−10 mV 的 **761.09 ps**，最高能量为 FF、1.89 V、85 °C、−10 mV 的 **242.85 fJ**。

失配复跑沿用锁定的 ngspice 47 和原 32 个 seed。最终 RC 后仿的 ±10 mV 误判由 **15/64 降至 3/64**，双极性均正确的 seed 由 **17/32 增至 29/32**。等效失调均值由 −5.13 变为 −2.79 mV，样本标准差由 10.85 降至 8.04 mV。工作台展示两版 RC 后仿的逐项结果、逐 seed 判决和原始波形。 [测量和复跑说明](physical/verify/README.md#最终版全工况与失配复跑) · [前后对照数据](docs/post-layout/comparison.json)

## 复跑

在本目录执行。Windows 的原生测量使用 ngspice 47 命令行版。Python 3.10 或更高版本即可运行脚本。

```powershell
python py/bootstrap.py --check
```

新环境先用 `python py/bootstrap.py` 获取锁定的工具与模型。Windows 解包使用 7-Zip，若未自动发现可指定 `--seven-zip`。Linux 可用 `python3 py/bootstrap.py --pdk-only` 安装模型，再将 `--ngspice` 指向已安装的命令行可执行文件。

```powershell
python py/characterize.py --ngspice .tools/Spice64/bin/ngspice_con.exe --models .tools/sky130-comparator.lib.spice --out results/replay --jobs 8
python py/verify_results.py results/replay
python py/render_report.py results/replay/results.json
```

输出目录每次取新名字。首次复跑可在第一条命令加 `--smoke`，先生成 1 次标称瞬态仿真及日志。完整执行后双击 `results/replay/report.html`。每个仿真目录保存测试激励网表、ngspice 日志和原始波形数据，汇总另有 CSV、JSON 和 SHA-256 清单。原始 deck 与同目录模型路径、网表快照可用命令行独立复查。

### 公开仿真证据

`docs/evidence/` 保留 54 个 PVT 条件、12 组尺寸、32 次局部失配和其余扫参的数值。随附 29 份按原始 SHA-256 核对的瞬态波形，覆盖标称判决、最差角、供电上限、步长收敛与代表性失配及灵敏度，表中的原始波形链接对应已归档样本。 [证据文件校验和](docs/evidence/SHA256SUMS)

重新运行完整测量后，可生成同一结构的精简报告，汇总表保留其余实验的数值。

```powershell
python py/publish_evidence.py results/replay --docs results/portable
```

## 工艺模型与参考资料

本地最小模型选择器调用原始 SKY130A BSIM 卡和公共参数文件，保留 TT、SS、FF 及 `tt_mm`。模型归档固定到 open_pdks `b344c97e`。使用的 `libs.tech/ngspice` 与 `libs.ref/sky130_fd_pr/spice` 文件已和官方 Ciel 对应版本逐字节核对，具体哈希见锁文件。 [Ciel 官方发布](https://github.com/fossi-foundation/ciel-releases/releases/tag/sky130-b344c97eacc2aaf8e14ae7e43e2e9dc0871de2c0) · [SKY130 器件模型说明](https://skywater-pdk.readthedocs.io/en/main/rules/device-details.html)

四节点预充和正反馈工作过程参考 Razavi。网表尺寸、测试激励、测量算法和报告按本项目的 1.8 V、50 MHz 模拟前端场景实现。 [StrongARM 结构](https://seas.ucla.edu/brweb/papers/Journals/BR_Magzine4.pdf) · [比较器设计取舍](https://www.ee.ucla.edu/~brweb/papers/Journals/BR_SSCM_4_2020.pdf) · [ngspice 数据导出](https://nmg.gitlab.io/ngspice-manual/interactiveinterpreter/commands/wrdata_writedatatoafile_simpletable.html)

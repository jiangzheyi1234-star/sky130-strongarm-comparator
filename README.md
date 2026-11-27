# SKY130 StrongARM 动态比较器

面向采样接口的 1.8 V 全差分时钟比较器。项目从晶体管拓扑和尺寸设计出发，用 SKY130A 的 1.8 V MOS 模型及 ngspice 建立仿真，再从原始波形提取传播延迟、每次判决能量、平均功耗和输入等效判决阈值。

- [在线仿真报告](https://jiangzheyi1234-star.github.io/sky130-strongarm-comparator/) 可选择波形、查看 PVT 结果、比较尺寸并查看失配分布。克隆后也可离线打开 `docs/index.html`。
- [版图与后仿真](https://jiangzheyi1234-star.github.io/sky130-strongarm-comparator/#physical) 可查看 GDS、DRC/LVS、RC 网表和共用时间轴的前后仿真波形。
- [最终版 PVT 与失配](https://jiangzheyi1234-star.github.io/sky130-strongarm-comparator/#post-layout) 对照两版实际 RC 后仿，按工况、原 seed 和独立 seed 查看日志、激励与波形。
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

标称数据使用 TT、1.8 V、27 °C、0.95 V 共模、±10 mV 输入差分及每侧 20 fF 负载。这批尺寸扫描、54 点 PVT 和局部失配数据对应初始原理图的选型。下节展示实际版图及配对后仿。 [PVT 数据](docs/evidence/pvt.csv) · [失配数据](docs/evidence/monte_carlo.csv)

## 版图与后仿真

沿用 11 管 StrongARM。用分时钟阶段的供电积分定位 FF 能量超限，调整 Metal4 时钟布线和器件尺寸。随后对 ±10 mV 的误判做失配参数隔离，扩大输入对 W/L、接触边界、尾管和差分走线的实际版图搜索。

| 代表工况（RC 后仿） | 上版 | 本版 |
| --- | ---: | ---: |
| SS · 1.62 V · −40 °C · −10 mV 延迟 | 728.78 ps | **720.02 ps** |
| FF · 1.89 V · 85 °C · +10 mV 能量 | 231.61 fJ | **244.17 fJ** |
| FF · 1.89 V · 85 °C · −10 mV 能量 | 242.85 fJ | **244.72 fJ** |

源版图与 GDS 回读均为 **0 处 DRC 违规**，Netgen LVS 匹配 **11 个器件、10 个网络、7 个端口**，分布式 RC 网表含 **165 个电阻、120 个非零电容**。 [SPICE 网表](spice/strongarm_balanced.sp) · [版图与优化记录](physical/README.md)

## 最终版全工况与失配验证

TT、SS、FF 与 3 个供电电压、3 个温度及两种输入极性做全组合。**54/54 组 RC 后仿**同时通过判决、延迟与能量门限。全矩阵最慢有效延迟为 **798.59 ps**（SS、1.62 V、85 °C、+10 mV），最高能量为 **244.72 fJ**。

| 局部失配样本（TT、1.80 V、27 °C） | 上版 ±10 mV 误判 | 本版 ±10 mV 误判 |
| --- | ---: | ---: |
| 原 32 个 seed，参与设计筛选 | 3/64 | **1/64** |
| 独立 64 个 seed，冻结两版后复测 | 11/128 | **6/128** |

原 32 个 seed 另用同一个 seed 二分提取失调，RC 后仿样本标准差为 **8.04 → 5.93 mV**。独立批次逐个施加真实的两种输入极性，每版保留 128 次判决记录。按相同 seed 与极性配对，独立批次恢复 **11** 次、新增功能异常 **6** 次。Seed 9129 的 +10 mV 后仿判决正确，能量从 199.10 fJ 变为 266.72 fJ，单独启动复跑的波形与该批次逐字节一致。 [该点的本版波形](docs/post-layout/holdout/runs/current-9129/positive.dat.gz) · [测量说明](physical/verify/README.md#最终版全工况与失配复跑) · [独立 Seed 工作台](https://jiangzheyi1234-star.github.io/sky130-strongarm-comparator/#holdout) · [冻结记录](docs/post-layout/holdout/freeze.json)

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

# 物理验证与寄生后仿真

在 Linux 或 WSL 中运行。准备 Magic 8.3.597 或更新版本、Netgen LVS、ngspice，以及与本项目模型匹配的 SKY130A PDK。`--pdk` 指向含 `libs.tech/magic` 与 `libs.tech/netgen` 的 `sky130A` 安装目录。模拟器使用上一阶段已锁定的 SKY130 1.8 V 晶体管模型。

```bash
python3 physical/verify/run_physical.py \
  --pdk "$PDK_ROOT/sky130A" --magic magic --netgen netgen-lvs \
  --ngspice ngspice --out results/physical-replay --extended
```

在新的结果目录内保留原始布局与前仿真网表快照。若需改变局部工具位置，通过相应参数指定可执行文件。

| 检查 | 执行逻辑与证据 |
| --- | --- |
| DRC | Magic 采用 SKY130A `drc(full)` 运行全单元规则检查，保留错误计数和执行日志。通过后导出 GDS，独立回读并复查全规则 DRC。 |
| LVS | Magic 生成无寄生的器件连接网表。默认将 `spice/strongarm_refined.sp` 展开为 Netgen 可读的参考。独立核查器件的型号和 W/L，再用 SKY130A setup 比对连线与 7 个端口。 |
| PEX | Magic 开启衬底电容、耦合电容和分布式路线电阻提取，保留最终网表和 `.res.ext` 电阻网络。器件的扩散结面积与周长保留在 MOS 参数中。零值电容占位符单独计数。 |
| 后仿真 | 相同 ngspice 可执行文件、模型工艺角、电源、温度、输入差分、时钟及每侧 20 fF 负载分别运行原理图和 RC 网表。脚本沿用前仿真的延迟、能量和摆幅测量方法，并保留实际判定。 |

默认比较 TT、1.8 V、27 °C 下的正负 10 mV。启用 `--extended` 后再测 SS、1.62 V、−40 °C 及 FF、1.89 V、85 °C 的两种极性。相同的 1.2 ns 延迟与 250 fJ 核心能量门限用于各组前后仿真。复跑历史版时，传入相应 `--layout` 并选择 `--design balanced`、`--design robust`、`--design timing` 或 `--design energy`。紧凑版和宽扩散版的验证选项为 `--design baseline`。

归档结果使用 Magic 8.3.708、Netgen 1.5.133 和 ngspice 42。脚本退出码 `0` 表示全部检查与指定仿真工况通过，`1` 表示 DRC/LVS 等物理检查未通过，`2` 表示运行错误，`3` 表示证据已生成而至少一条前后仿真触及性能门限。旧版归档保留 FF 两条能量超限，优化版六条均通过。

`physical.json` 保存可绘制数据，`SHA256SUMS` 记录归档文件的字节。`drc.rpt`、`lvs.rpt`、`strongarm.res.ext`、`strongarm.pex.spice` 和各运行的波形、网表及日志可用于复核。DRC/LVS 的通过状态描述物理检查，仿真状态按各工况的原始测量判定。 [Magic RC 提取说明](https://www.opencircuitdesign.com/magic/howto.html)

## 最终版全工况与失配复跑

全工况复跑读取已封存的最终版 PEX、同尺寸原理图和原 54 组工况。共同激励为 50 MHz、100 ps 时钟边沿、0.95 V 共模及每侧 20 fF。延迟从 CLK 50% 到低输出 50%，供电能量在同一次完整时钟周期积分。判决时核对期望极性的 90%/10% 摆幅与预充复位，并分别检查 1.2 ns、250 fJ 门限。

```bash
python3 physical/verify/pvt_campaign.py --physical docs/physical-evidence \
  --ngspice .tools/physical/bin/ngspice --out results/pvt-replay --jobs 8
```

32 个局部器件失配样本使用原归档的 `tt_mm`、seed 3401 至 3432、TT 1.80 V 及 27 °C。历史与本次失配批次都使用 ngspice 47。对同尺寸原理图、后仿版和历史原理图分别直接施加两种输入极性。用同一 seed 二分夹逼翻转点时，取 CLK 50% 后 7.8 ns 的 `OUTP−OUTN` 极性，最终区间宽度至多 20 µV。原理图和 RC 网表的 11 个器件依照 LVS 角色对齐。后仿副本网表保留所有器件端子、W/L、扩散几何与寄生 R/C，只调整 MOS 行的名称和顺序。首、末 seed 及两种输入的逐器件 `vth0`、`toxe`、`voff`、`u0` 指纹已核对。直接输入试验单独记录实际误判和未建立摆幅的结果。

| 版本 | 双极性均正确（seed） | −10 mV 误判 | +10 mV 误判 | 失调均值 (mV) | 样本标准差 (mV) |
| --- | ---: | ---: | ---: | ---: | ---: |
| 历史原理图 | 19 / 32 | 7 / 32 | 6 / 32 | −1.33 | 10.04 |
| 时序版原理图 | 18 / 32 | 10 / 32 | 4 / 32 | −1.71 | 10.61 |
| 时序版 RC 后仿 | 17 / 32 | 11 / 32 | 4 / 32 | −5.13 | 10.85 |
| 失配优化版原理图 | 25 / 32 | 3 / 32 | 4 / 32 | +0.08 | 8.18 |
| 失配优化版 RC 后仿 | 29 / 32 | 3 / 32 | 0 / 32 | −2.79 | 8.04 |

时序版的 Seed 3402 在 −10 mV 时由同尺寸前仿正确变为 RC 后仿误判，第一轮失配优化版在相同 seed 和极性下恢复正确。两版 RC 对照实测恢复 14 次、出现 2 次新误判。第一轮全部 64 次测量能量达标，最高 229.20 fJ，正确判决的最大延迟为 613.25 ps。历史复测的 32 条重叠波形与归档逐字节一致。 [第一轮对照数据](https://github.com/jiangzheyi1234-star/sky130-strongarm-comparator/blob/75b8a8f2ac453e853511b4bdb5cc746c1e2e6cd4/docs/post-layout/comparison.json)

在 Windows PowerShell 中运行以下两条命令。准备原项目的 `results/verified` 归档进行历史回放。若只需复算最终版，可直接运行第一条，已有公开前仿证据在 `docs/evidence`。

```powershell
python physical/verify/mismatch_campaign.py --physical docs/physical-evidence --models .tools/sky130-comparator.lib.spice --ngspice .tools/Spice64/bin/ngspice_con.exe --out results/mismatch-replay --jobs 8
python physical/verify/historical_mismatch.py --original results/verified --models .tools/sky130-comparator.lib.spice --ngspice .tools/Spice64/bin/ngspice_con.exe --out results/historical-mismatch-replay --jobs 4
```

`holdout_campaign.py` 核对两版物理归档的 DRC/LVS/PEX 和网表 SHA-256。在首末原 seed 上验证两极性的批跑和独立启动是否得到相同波形，逐字节核对 8 对。随后对每个 seed 的两版 RC 分别施加 ±10 mV。本轮将上一版的独立批次 `9101–9164` 用于定位、筛选和回归，再对已冻结的两版布局测 `10101–10164`。发布时，上一版在历史批次的 128 条波形还须与上一版公开归档逐字节一致。输入等效失调的二分估计沿用原 32 个 seed。 [Seed 9129 能量定位](tt_9129_diagnosis.md)

```powershell
python physical/verify/holdout_campaign.py --previous docs/physical-evidence/initial --current docs/physical-evidence --models .tools/sky130-comparator.lib.spice --ngspice .tools/Spice64/bin/ngspice_con.exe --first-seed 9101 --diagnostic-seed 9129 --out results/seed-retest --jobs 6
python physical/verify/holdout_campaign.py --previous docs/physical-evidence/initial --current docs/physical-evidence --models .tools/sky130-comparator.lib.spice --ngspice .tools/Spice64/bin/ngspice_con.exe --first-seed 10101 --out results/holdout-replay --jobs 6
```

将 `docs/evidence` 与 `docs/physical-evidence` 复制到新报告目录，再运行下方命令重建页面。发布脚本核对归档哈希，用 gzip 无损封装原始采样。页面链接可打开激励、日志、实测输入波形与二分区间端点，完整搜索记录留在原始仿真输出目录。

```bash
mkdir -p results/characterization-site
cp -R docs/evidence docs/physical-evidence results/characterization-site/
mkdir -p results/previous-release
git archive a1b7b042 docs/post-layout | tar -x -C results/previous-release
python3 py/publish_characterization.py --pvt results/pvt-replay --mismatch results/mismatch-replay \
  --historical-mismatch results/historical-mismatch-replay \
  --previous results/previous-release/docs/post-layout --retest results/seed-retest --holdout results/holdout-replay \
  --docs results/characterization-site
```

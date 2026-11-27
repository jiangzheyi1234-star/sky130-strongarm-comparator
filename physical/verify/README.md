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
| LVS | Magic 生成无寄生的器件连接网表。默认将最终版 `spice/strongarm_timing.sp` 展开为 Netgen 可读的参考。独立核查器件的型号和 W/L，再用 SKY130A setup 比对连线与 7 个端口。 |
| PEX | Magic 开启衬底电容、耦合电容和分布式路线电阻提取，保留最终网表和 `.res.ext` 电阻网络。器件的扩散结面积与周长保留在 MOS 参数中。零值电容占位符单独计数。 |
| 后仿真 | 相同 ngspice 可执行文件、模型工艺角、电源、温度、输入差分、时钟及每侧 20 fF 负载分别运行原理图和 RC 网表。脚本沿用前仿真的延迟、能量和摆幅测量方法，并保留实际判定。 |

默认比较 TT、1.8 V、27 °C 下的正负 10 mV。启用 `--extended` 后再测 SS、1.62 V、−40 °C 及 FF、1.89 V、85 °C 的两种极性。相同的 1.2 ns 延迟与 250 fJ 核心能量门限用于各组前后仿真。复跑节能版时传入相应 `--layout` 并指定 `--design energy`。复跑紧凑版或宽扩散版时传入相应布局并指定 `--design baseline`。

归档结果使用 Magic 8.3.708、Netgen 1.5.133 和 ngspice 42。脚本退出码 `0` 表示全部检查与指定仿真工况通过，`1` 表示 DRC/LVS 等物理检查未通过，`2` 表示运行错误，`3` 表示证据已生成而至少一条前后仿真触及性能门限。旧版归档保留 FF 两条能量超限，优化版六条均通过。

`physical.json` 保存可绘制数据，`SHA256SUMS` 记录归档文件的字节。`drc.rpt`、`lvs.rpt`、`strongarm.res.ext`、`strongarm.pex.spice` 和各运行的波形、网表及日志可用于复核。DRC/LVS 的通过状态描述物理检查，仿真状态按各工况的原始测量判定。 [Magic RC 提取说明](https://www.opencircuitdesign.com/magic/howto.html)

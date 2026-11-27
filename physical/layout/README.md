# StrongARM 版图

`strongarm.mag` 是可在 Magic 中编辑的 SKY130A 单元，`strongarm.gds` 是由此输出的 GDSII stream。`generate_layout.py` 在 5 nm 网格上重建该单元，在同一套几何定义中绘制 `strongarm-layout.svg`。

输入对、再生对和预充对沿中心线镜像摆放。PMOS 共享 N-well，阱内两组接触接 VDD。两侧和输入对附近的衬底接触接 VSS。器件以局部互连与 Metal1 接到 Metal2 竖向走线。Metal3 汇集信号和电源，节能版的时钟用 Metal4 汇集，由各站点直接落到栅极支路。端口为 `inp inn clk outp outn vdd vss`，内部标注 `dinp`、`dinn` 和 `tail`。

初版 Magic 全规则检查在输入对与中央衬底接触之间报告 5 处间距问题。将两组中央衬底接触向内、向上对称移动，输入有源区与衬底接触的横向净空由 0.020 µm 增至 0.275 µm，并把 Metal2 走线宽度调整为 0.400 µm，得到第一版 DRC 清洁布局。

第一版宽扩散区布局的 TT 后仿真能量超过 250 fJ 目标。将栅中心至源漏扩散边缘的距离由 1.130 µm 缩为 0.450 µm，以局部互连把接触引到原 Metal1 走线列。输入管每侧源漏面积由 4.16 µm² 降为 1.44 µm²，器件 W/L 保持原值。版图源文件与重新导入的 GDS 均通过 `drc(full)`，Netgen 匹配 11 个器件和 10 个归并网络。

| 后仿真工况 | 宽扩散区能量 | 紧凑扩散区能量 | 紧凑扩散区延迟 |
| --- | ---: | ---: | ---: |
| TT，+10 mV | 269.84 fJ | 227.85 fJ | 415.52 ps |
| TT，−10 mV | 287.20 fJ | 248.01 fJ | 480.06 ps |

紧凑扩散区版的 FF 两点仍超过目标。节能版保留这套局部接触结构，将布线列中心距从 3.00 µm 调整为 2.00 µm，并改变 MOS 宽度，沟道长度保持一致。

| 角色 | 数量 | 紧凑版 W (µm) | 节能版 W (µm) | L (µm) |
| --- | ---: | ---: | ---: | ---: |
| 输入 NMOS | 2 | 4.00 | 2.80 | 0.18 |
| 尾 NMOS | 1 | 4.50 | 2.35 | 0.15 |
| 再生 NMOS | 2 | 1.50 | 1.20 | 0.15 |
| 再生 PMOS | 2 | 1.80 | 0.55 | 0.15 |
| 预充 PMOS | 4 | 1.20 | 0.50 | 0.15 |

节能版的几何外接矩形为 24.100 µm × 21.395 µm，FF 两点降至 219.74 / 235.46 fJ。该版及最终版的源版图与 GDS 回读均通过 `drc(full)`，Netgen LVS 核对 11 个器件、10 个网络和 7 个端口。

为恢复 SS 判决速度，时序版将两只输入 NMOS 的 W/L 改为 3.80 / 0.15 µm，尾管改为 2.15 / 0.15 µm，保留 Metal4 时钟和 2.00 µm 布线列中心距。时序版的 SS 负输入延迟为 738.75 ps，FF 两点为 224.20 / 238.35 fJ。 [验证条件与六点数据](../README.md#ss-延迟定位与优化)

第一轮失配优化版进一步将输入 NMOS W/L 改为 5.30 / 0.22 µm，尾管宽度为 1.95 µm，再生 NMOS 为 1.10 µm，再生 PMOS 和预充 PMOS 均为 0.42 µm。两只输入 NMOS 的中心下移 0.40 µm，两只再生 PMOS 的中心上移 0.15 µm，使修改后的有源区、栅接触和局部互连满足间距。2.00 µm 列间距和 Metal4 时钟通道保持一致。 [失配定位与尺寸取舍](../README.md#10-mv-失配定位与优化)

第二轮把输入对 W/L 扩到 6.60 / 0.30 µm，尾管 W 为 1.50 µm，再生 NMOS W 为 0.96 µm。Metal4 时钟干线保留。输出采用镜像半主干及 Metal3/Metal1 跨接，并缩短部分差分和尾管接触支路。第三轮保留这一走线结构，将输入对 W/L 改为 6.40 / 0.33 µm，尾管 W 增至 1.72 µm，再生 NMOS W 改为 0.98 µm。 [第三轮筛选记录](../README.md#第三轮再生能量与高温时序)

## 复现

使用 Python 3.10 或更新版本生成 .mag 和 SVG。在工程根目录运行以下命令。

```bash
python3 physical/layout/generate_layout.py --preview physical/layout/strongarm-layout.svg
STRONGARM_MAG=physical/layout/strongarm.mag STRONGARM_GDS=physical/layout/strongarm.gds \
  magic -dnull -noconsole -rcfile "$PDK_ROOT/sky130A/libs.tech/magic/sky130A.magicrc" \
  < physical/layout/drc.tcl
```

可在空工作目录将 `STRONGARM_GDS_IN` 指向导出的 GDS，再将同样的 Tcl 喂给 Magic 复核 stream。

默认 `--variant refined` 生成目前的版图。用 `--variant balanced` 重建第二轮布局。第一轮失配优化版、时序版和节能版分别用 `--variant robust`、`--variant timing`、`--variant energy`，验证时用同名 `--design`。`--variant compact` 与 `--variant wide` 对应更早两版，验证时用 `--design baseline`。重建历史版时，将 `--out` 指向单独的目录并把对应文件传给验证脚本的 `--layout`。

# StrongARM 版图

`strongarm.mag` 是可在 Magic 中编辑的 SKY130A 单元，`strongarm.gds` 是由此输出的 GDSII stream。`generate_layout.py` 在 5 nm 网格上重建该单元，在同一套几何定义中绘制 `strongarm-layout.svg`。

版图保持前仿真的 11 只 1.8 V MOS 器件尺寸。输入对、再生对和预充对沿中心线镜像摆放。输入管为 4.00 µm / 0.18 µm，尾管为 4.50 µm / 0.15 µm。PMOS 共享 N-well，阱内两组接触接 VDD。两侧和输入对附近的衬底接触接 VSS。器件用局部互连与 Metal1 接到 Metal2 竖向走线，Metal3 汇集横向网络。端口顺序为 `inp inn clk outp outn vdd vss`，内部标注 `dinp`、`dinn` 和 `tail`。

初版 Magic 全规则检查在输入对与中央衬底接触之间报告 5 处间距问题。将两组中央衬底接触向内、向上对称移动，输入有源区与衬底接触的横向净空由 0.020 µm 增至 0.275 µm，并把 Metal2 走线宽度调整为 0.400 µm，得到第一版 DRC 清洁布局。

第一版宽扩散区布局的 TT 后仿真能量超过 250 fJ 目标。将栅中心至源漏扩散边缘的距离由 1.130 µm 缩为 0.450 µm，以局部互连把接触引到原 Metal1 走线列。输入管每侧源漏面积由 4.16 µm² 降为 1.44 µm²，器件 W/L 保持原值。版图源文件与重新导入的 GDS 均通过 `drc(full)`，Netgen 匹配 11 个器件和 10 个归并网络。

| 后仿真工况 | 宽扩散区能量 | 紧凑扩散区能量 | 紧凑扩散区延迟 |
| --- | ---: | ---: | ---: |
| TT，+10 mV | 269.84 fJ | 227.85 fJ | 415.52 ps |
| TT，−10 mV | 287.20 fJ | 248.01 fJ | 480.06 ps |

6 个代表工况均完成正确判决和电平恢复，TT 和 SS 的 4 个工况通过原有能量和延迟目标。FF 的 2 个工况能量仍为 266.51 fJ 和 317.20 fJ，超出 250 fJ 目标。各工况的相同激励条件、网表、测量和波形见验证报告。

单元几何外接矩形约为 34.10 µm × 20.57 µm。检查范围为当前 SKY130A 开放工艺规则下的独立比较器单元。

## 复现

使用 Python 3.10 或更新版本生成 .mag 和 SVG。在工程根目录运行以下命令。

```bash
python3 physical/layout/generate_layout.py --preview physical/layout/strongarm-layout.svg
STRONGARM_MAG=physical/layout/strongarm.mag STRONGARM_GDS=physical/layout/strongarm.gds \
  magic -dnull -noconsole -rcfile "$PDK_ROOT/sky130A/libs.tech/magic/sky130A.magicrc" \
  < physical/layout/drc.tcl
```

可在空工作目录将 `STRONGARM_GDS_IN` 指向导出的 GDS，再将同样的 Tcl 喂给 Magic 复核 stream。

用 `generate_layout.py --variant wide --out <新目录>/strongarm.mag` 可复现第一版清洁布局的有源区与走线。将输出保存在单独目录，可沿用同一套 DRC、LVS 与寄生提取流程复核两版。

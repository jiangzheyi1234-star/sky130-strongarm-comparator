# 原版三个失配误判的器件定位

在 `robust` 版同尺寸原理图和寄生网表中，seed 3421、3423、3430 均在 −10 mV 错判。三组输出均达到满摆幅，复位和能量检查通过。提取的带符号判决阈值如下。

| 原种子 | 原理图（mV） | RC 后仿（mV） |
| --- | ---: | ---: |
| 3421 | −10.986 | −14.814 |
| 3423 | −26.396 | −28.115 |
| 3430 | −13.701 | −17.314 |

在封存的 `robust` PEX 上保留所有电阻、电容、器件几何及激励。用固定种子读取各实例的 BSIM 模型参数，再分别在独立 ngspice 会话中将某一对器件的 `VTH0`、`TOXE`、`VOFF`、`U0` 设成该对参数的均值。用 `showmod` 核对实际写入的模型参数，再观察 −10 mV 判决。

| 每次等化的器件对 | 3421 | 3423 | 3430 |
| --- | --- | --- | --- |
| 原始 PEX 对照 | 误判 | 误判 | 误判 |
| 输入 NMOS 对 | 正确 | 正确 | 正确 |
| 再生 NMOS 对 | 误判 | 误判 | 误判 |
| 内部节点预充 PMOS 对 | 误判 | 误判 | 误判 |

把已封存的上一版 `robust` 版图验证目录路径放入 `ROBUST_PHYSICAL`，按[物理验证说明](README.md)准备原版 ngspice 47 和锁定的 SKY130 模型选择器。运行以下命令生成参数读回、仿真日志和原始波形。`--out` 取未使用的目录。

```bash
python3 physical/verify/diagnose_input_mismatch.py \
  --physical "$ROBUST_PHYSICAL" \
  --models "$MODEL_SELECTOR" \
  --ngspice "$NGSPICE47" \
  --out results/input-mismatch-diagnosis
```

结果支持优先优化输入对的匹配面积。等化仿真只用于分辨器件对的贡献，正式回归和独立种子对照使用实际提取网表和原始模型。

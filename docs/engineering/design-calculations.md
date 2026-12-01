# StrongARM 设计估算与前后仿对照

对象是 `refined` 版 11 管 StrongARM。初始差分由输入对的电流差建立，在小输入差分下可近似为 `ΔI ≈ gm,input × ΔVIN`。尾管改变评估电流和内部共模轨迹。输出被再生对放大后，在有限窗口内完成判决。下面分别核对参与再生的电容、再生时间尺度和核心能量。 [晶体管网表](../../spice/strongarm_refined.sp) · [Razavi 对 StrongARM 各相位的分析](https://www.seas.ucla.edu/brweb/papers/Journals/BR_Magzine4.pdf)

## 早期放电与差分建立

前仿的第二次时钟上升至 90% 后，取内部共模 `(DINP + DINN)/2` 从 0.90 VDD 放电到 0.75 VDD 的区间。正向 +10 mV 输入时，观测 `DINN − DINP` 的增长。1 ps 步长复跑在区间末端的输出差分幅值仍约 1 mV，表中衡量的是输入漏端先建立差分的阶段。

独立估算用同尺寸的完整晶体管电路，夹持时钟和两路输出在 VDD，两个输入固定为 0.955 V 和 0.945 V，两个 DIN 节点固定在区间中点 0.825 VDD。DC 得到夹持源送入 DUT 的平均放电电流 `ICM = (IP + IN)/2` 与差分电流 `IΔ = IP − IN`。依次施加同相与反相的 100 MHz 单位激励求得 `CCM` 和 `CΔ,DIN`。在区间内将这些量视为常数，有 `Δt ≈ CCM × (0.15 VDD)/ICM`，`Δ(DINN − DINP) ≈ IΔ × Δt/CΔ,DIN`。TT 的 `ICM/IΔ` 为 116.15/10.29 µA，`CCM/CΔ,DIN` 为 2.791/2.752 fF，SS 对应 77.31/7.08 µA 和 2.974/2.930 fF。

| 原理图工况 | 放电时间估算 / 归档 / 1 ps 复跑 (ps) | DIN 差分增量估算 / 归档 / 1 ps 复跑 (mV) | 相对 1 ps 复跑的残差 |
| --- | ---: | ---: | --- |
| TT · 1.80 V · 27 °C | 6.49 / 7.21 / 7.19 | 24.25 / 20.89 / 21.30 | −0.71 ps，+2.95 mV |
| SS · 1.62 V · 85 °C | 9.35 / 9.57 / 9.54 | 22.60 / 18.51 / 18.75 | −0.19 ps，+3.85 mV |

冻结后的电流、电容是局部近似。瞬态中的时钟边沿和 DIN 电压变化令差分电流与电容随时间移动，也可能引入耦合电流。TT 和 SS 复跑均呈现约 3～4 mV 的差分高估。1 ps 复跑采用相同网表和激励，以细步长从仿真波形测得短放电区间。 [TT 内部波形](../physical-evidence/runs/tt-p-pre/trace.dat) · [SS 内部波形](../post-layout/pvt/runs/pvt-ss-2-p-pre/trace.dat.gz)

## 差分输出的显式电容

每端测试负载为 20 fF。把 `outp.*`、`outn.*` 分别近似为等势节点组，暂把时钟、供电及其他节点视为交流固定。最终 RC 网表中，两个输出组分别有 3.96768 和 3.78935 fF 耦合到其他节点，两个输出组之间的互容为 1.80031 fF。差分激励时两端反向移动，互容在等效的每端差分负载上贡献 `2 × 1.80031 fF`，组内跨接电容在等势假设下无贡献。

`CΔ,explicit = 20 + (3.96768 + 3.78935)/2 + 2 × 1.80031 = 27.47914 fF`

同法算得 `balanced` 版为 27.48189 fF。这里的显式电容算术便于核对布线负载。MOS 的偏置相关电容、内部节点响应和分布式 R 由下节小信号仿真纳入。 [最终 RC 网表](../physical-evidence/strongarm.pex.spice) · [上版 RC 网表](../physical-evidence/initial/strongarm.pex.spice)

## 小信号再生估算

另建独立 ngspice AC 激励。在各工艺角与温度下把时钟保持在 VDD，两个输入置于 0.95 V，将两路输出的直流工作点夹持在 VDD/2。夹持源分别施加 `+0.5 V` 和 `−0.5 V` 的反相 AC 相量，使差分相量恰为 1 V。令 `IΔ = I(VCP) − I(VCN)`，电流正方向取各输出流向夹持源，定义 `YΔ = IΔ/ΔVOUT = GΔ − jωCΔ`。使用 100 MHz 单点的 `Re(YΔ)` 与 `−Im(YΔ)/ω` 提取 GΔ 和 CΔ。

释放夹持并在线性模型下，差分节点满足 `CΔ × dΔVOUT/dt ≈ GΔ × ΔVOUT`，故再生时间常数 `τ ≈ CΔ/GΔ`。令输出差分从 0.1 VDD 增至 0.3 VDD，则估算该段用时 `Δt ≈ τ × ln(3)`。该近似来自定工作点的正反馈指数增长。 [Razavi 再生模型](https://www.seas.ucla.edu/brweb/papers/Journals/BR_SSCM_4_2020.pdf#page=5)

对照波形来自既有的正向 +10 mV 瞬态实验。工况为 0.95 V 输入共模、50 MHz、100 ps 时钟边沿和每端 20 fF。取第二个时钟上升沿，线性插值计算差分两次阈值交点。残差为估算减波形测量。AC 参数由独立激励冻结，归档瞬态仅用于对照。

| 工艺角与网表 | GΔ (µS) | CΔ (fF) | τ (ps) | 差分段估算 (ps) | 差分段仿真 (ps) | 残差 (ps) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| TT · 1.80 V · 27 °C · refined 前仿 | 203.78 | 22.77 | 111.73 | 122.75 | 131.34 | −8.58 |
| TT · 1.80 V · 27 °C · refined 后仿 | 180.26 | 30.95 | 171.71 | 188.64 | 202.40 | −13.76 |
| SS · 1.62 V · 85 °C · refined 前仿 | 75.93 | 22.93 | 302.02 | 331.80 | 225.94 | +105.86 |
| SS · 1.62 V · 85 °C · refined 后仿 | 71.71 | 31.27 | 436.05 | 479.04 | 322.83 | +156.21 |
| SS · 1.62 V · 85 °C · balanced 后仿 | 70.25 | 31.23 | 444.59 | 488.43 | 320.22 | +168.21 |

TT 和 SS 的模型均给出寄生增加后的再生时间变长。TT 两个残差约 −7%。SS 的 refined 残差约 +47% 至 +48%；例如后仿波形在测量区间内的输出共模由 1.091 V 变为 0.853 V，高于 AC 固定的 0.810 V。该偏置变化及大信号导通状态限制了冻结工作点估算的精度。比较器的规格延迟采用 CLK 50% 到低输出 50%，它还受早期差分建立和放电影响，另按原瞬态口径核对。 [TT 前仿](../physical-evidence/runs/tt-p-pre/trace.dat) · [TT 后仿](../physical-evidence/runs/tt-p-post/trace.dat) · [SS 前仿](../post-layout/pvt/runs/pvt-ss-2-p-pre/trace.dat.gz) · [SS 后仿](../post-layout/pvt/runs/pvt-ss-2-p-post/trace.dat.gz)

## 尾管选型与 ECO 归因

尾管保持 `L = 0.15 µm`，W 从 1.50 增到 1.72 µm。若固定端电压、忽略几何寄生变化，并用一阶 MOS 模型近似电流和 W 成比例，比例为 `1.72/1.50 = 1.147`，可作为增大评估电流的粗估。实际版图同时将输入对从 6.60/0.30 改为 6.40/0.33 µm、再生 NMOS 宽度由 0.96 调到 0.98 µm，并重新提取 RC。从相同 SS 高温正输入的仿真波形测得，整段规格延迟由 798.59 降到 763.34 ps，表中的差分段由 320.22 变为 322.83 ps。整体改善按整组 ECO 记录。

单因素诊断采用 `balanced` 的固定 RC 和扩散，另测较小的尾管变更 `1.50 → 1.64 µm`。同一 SS 条件的整段延迟由 798.59 降到 769.26 ps；TT 的 seed 9129 在正输入下由 266.72 降到 253.14 fJ。诊断用于选择方向，最终规格仍以实际重提取的完整网表评定。 [固定 RC 诊断与候选试验](../../physical/verify/tt_9129_diagnosis.md) · [完整 ECO](../../physical/README.md#第三轮再生能量与高温时序)

## 供电能量估算

若每次判决只有一端外部 20 fF 输出负载从 0 充回 VDD，则理想电源对该负载交付 `CLOAD × VDD²`，TT 为 64.80 fJ，SS 为 52.49 fJ。这是单个外部负载的参考量。对最终版本的仿真波形做整周期积分 `∫−VDD × I(VSUP) dt`，得到 TT 前仿 / 后仿 **149.19 / 214.95 fJ**，SS 前仿 / 后仿 **123.75 / 181.11 fJ**。瞬态积分还覆盖内部预充、寄生充放电与评估期间的支路导通。TT 后仿 50 MHz 的核心平均功耗约为 10.75 µW。 [同工况的能量定义与判定门限](../../physical/verify/README.md#最终版全工况与失配复跑)

## 复跑与验证证据

准备仓库已锁定的 SKY130A 模型与 ngspice。Windows 上在仓库根目录执行，`--out` 使用新的目录。

```powershell
python py/bootstrap.py --check
python physical/verify/estimate_regeneration.py --ngspice .tools/Spice64/bin/ngspice_con.exe --out results/delivery-theory/replay
```

本次使用 ngspice 47。脚本核对输入网表与瞬态归档的 SHA-256。输出含 AC deck、日志、原始导纳采样、1 ps 前仿复跑及 `regeneration.json`，其中包含各段估算、残差和原始输入哈希。已归档的瞬态对照保留其原工艺角、激励及版本。 [复跑脚本](../../physical/verify/estimate_regeneration.py) · [锁定工具链](../../toolchain.lock.json)

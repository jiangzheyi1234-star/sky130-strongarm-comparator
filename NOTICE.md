# 工具、模型与参考资料

本仓库包含项目的 SPICE 网表、测量脚本、报告生成脚本和工程文档。仿真额定范围和证据说明见[设计记录](docs/design.md)。

- **ngspice 47** 由 [ngspice 项目](https://ngspice.sourceforge.io/) 发布。发行包及许可从上游获取，下载位置和 SHA-256 固定在 [toolchain.lock.json](toolchain.lock.json)。
- **SKY130A 器件模型**遵循 [SkyWater 开源 PDK 的 Apache-2.0 许可](https://github.com/google/skywater-pdk/blob/main/LICENSE)。项目使用 `open_pdks` 构建的 SKY130A 文件，对应的 Ciel 版本和镜像摘要记录在锁文件中。
- **电路拓扑参考** Behzad Razavi 的《The StrongARM Latch》。公开原理图由项目绘制，对应实际仿真网表。 [论文](https://seas.ucla.edu/brweb/papers/Journals/BR_Magzine4.pdf)

公开证据包中的网表、日志和原始波形均出自该项目的仿真。从上游取得的仿真器、工艺模型及其许可文件由 `py/bootstrap.py` 安装于本地 `.tools/`。

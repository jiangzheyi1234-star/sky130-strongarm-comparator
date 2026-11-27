# 版图工具链

工具链使用 Magic 8.3.708、Netgen 1.5.133 和 SKY130A 的 `b344c97e` 工艺包。`artifacts.json` 记录下载与校验值。脚本在 Ubuntu 24.04 x86-64 或该版本的 WSL 2 发行版运行，Windows 主机需要自带 `tar.exe`，Linux 主机需要 `tar` 与 `zstd`。

```powershell
python physical/toolchain/bootstrap.py --distro Ubuntu
python physical/toolchain/bootstrap.py --distro Ubuntu --check
```

下载和解包均在 `.tools/physical` 内，运行包与 PDK 安装文件按 `.gitignore` 留在本地。脚本也准备了 Linux 的 ngspice 42 入口。要和原前仿真做数值对比时，使用测试报告注明的模拟器及同一套模型和工况。

在 Linux shell 的仓库根目录中，工具入口为 `.tools/physical/bin/magic`、`.tools/physical/bin/netgen` 和 `.tools/physical/bin/ngspice`。Magic 初始化文件是 `.tools/physical/pdk/sky130A/libs.tech/magic/sky130A.magicrc`，Netgen 工艺设置文件是 `.tools/physical/pdk/sky130A/libs.tech/netgen/sky130A_setup.tcl`。

[Magic 官方发布](https://github.com/RTimothyEdwards/magic/releases/tag/8.3.708) · [FOSSi Ciel SKY130 工艺发布](https://github.com/fossi-foundation/ciel-releases/releases/tag/sky130-b344c97eacc2aaf8e14ae7e43e2e9dc0871de2c0)

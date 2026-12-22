# 板级接线与移植边界

目标为本工作区的 RK3288 / 7288MB 板，不能直接把 Firefly/Tinker 板的 DTB 当作本板 DTB。Linux DT 基准为稳定树 `gregkh/linux` 的 v6.12.122，下载文件和 SHA-256 在 `cache/linux-dt/sources.json`。已用 cpp/dtc 编译三个 DTB，并检查主要结构约束；尚未运行完整 `dtbs_check`，Debian/主线内核上板结果见 ../hardware-tests/README.md，不能由此代替电路审查。

| 项目 | 本板证据 | 新绑定与当前处理 |
|---|---|---|
| UART | 厂商 UART2，ff690000，115200，原系统 ttyFIQ0 | 主线 8250-DW，console=ttyS2,115200n8，earlycon UART MMIO32；不沿用厂商 FIQ 节点 |
| DDR | 两通道共 2 GiB；原引导 DDR 400 MHz | memory@0 为 0..0x80000000；复用公开 400 MHz DDR/SPL 输入，未验证独立冷启，不在 Linux 中重编 DDR 初始化 |
| SD | J2，旧 ff0c0000/mmc1；v4 已只读读取 SA08G | 主线 sdmmc；4 位、25 MHz、broken-cd、禁用 1.8 V；固定 3.3 V 为工作假设，无猜测供电 GPIO；上板测电压/卡检测 |
| eMMC | H8G4a2，ff0f0000；原盘完整备份 | 默认 DT status=disabled；根系统按 SD 分区 PARTUUID 挂载，不创建到原 eMMC 的 fstab 条目 |
| PMIC | 原 DT：i2c@ff650000/rk808@1b；DCDC1 vdd_arm，DCDC2 vdd_gpu，DCDC4 vccio | 主线 i2c0、RK808 DCDC/LDO 标准命名；GPIO0_A4 IRQ 为候选映射；不复制 ACT8846、DVS GPIO 或未确认输入供电关系；保持各原 LDO 电压，需复核电路 |
| CPU | 原 U-Boot ARM 600 MHz；RK808 供电已识别 | 实验 OPP 暂只留 600 MHz / 1.1 V，限制到保守频率；这不是已经验收的 DVFS 曲线 |
| 温控 | 原 DT 使用片内 TSADC、CRU 过热复位 | 启用主线 TSADC 和上游温度阈值，明确选择 CRU shutdown、不猜外部关闭 GPIO；冷却映射随限频 OPP 调整，需实测温度与保护 |
| GMAC | RGMII，外部 125 MHz，tx=0x28、rx=0x19；旧 reset-gpio=<gpio4,8,active-low> | assigned-clock、rgmii_pins、snps reset；GPIO4_B0 和复位时序为候选，尤其需测冷启动；不抄 Tinker 的 GPIO4_A7 |
| USB | ff500000 与 ff540000，板上两级 USB2514 Hub 已枚举 | 开启 EHCI/DWC2 Host 和对应 PHY；不猜 Hub 电源 GPIO；主线标注的 RK3288 OHCI erratum 保持禁用；默认 Type-A OTG 禁用；hdmi 测试 DTB 显式设为 Host |
| HDMI / GPU | 原系统 HDMI/VOP 和 Mali 已注册 | hdmi DTB 开启 VOP/MMU/HDMI，补齐 GPIO7_C3/C4 DDC 复用；desktop DTB 另启 Panfrost；GPU 暂限 100–300 MHz。本次 DDC/EDID 已验证，模拟电源映射仍需电路复核；不冒用其他板音频路由 |
| 音频 / 无线 | WM8960 有原机证据；Wi-Fi 未成功 | 首期不启用不确定的模拟声卡和无线节点。kernel.fragment 提供 WM8960 配置起点，I²S/MCLK/路由仍需补齐 |

`rk3288-7288mb.dtsi` 从上游 SoC 文件扩展，用符号引用重建板级连接，不沿用原 DT 的数字 phandle。`rk3288-7288mb.dts` 是首期串口/存储/网络版本；`rk3288-7288mb-desktop.dts` 用于下一阶段图形实验。默认 CPU/显示策略是实验准备，不构成安全电压或性能保证；应在本板用串口留日志、测各电源后逐项启用。

完整模式检查需要同版本 Linux 源码和 dtschema：将本板三个 .dts 与公共 .dtsi 文件加入该源码树的 `arch/arm/boot/dts/rockchip/`，在 Makefile 注册三个 DTB，再运行 `make ARCH=arm CROSS_COMPILE=arm-linux-gnueabihf- dtbs_check`。本地下游 compatible `local,rk3288-7288mb` 还需补板级 schema / vendor-prefix 登记。当前 VALIDATION.json 明确记录 dtbs_check_run=false，不把 dtc 编译等同于 schema 或硬件通过。

验收顺序：串口 → PMIC/SD 根 → DHCP/双向网络 → USB/HID → DRM/KMS 720p → Xorg 软件渲染 → Panfrost → RDP。保留原 eMMC，独立冷启动和整盘还原另验收。

2026-12-20 修正：上游 USB PHY 父节点默认 disabled，仅开启子端口不会产生 PHY provider；公共 DTS 现显式开启父节点，结构检查加入对应约束。HDMI DDC 的原板依据是 `sd-rescue/assets/board-original.dts` 中 i2c5-sda/scl 的 0x7c32/0x7c42 与 HDMI pinctrl-0。测试 DTB 将 OTG 设置为 Host，不包含 Gadget 功能验收。

2026-12-20 后续实测：用户确认 HDMI 文字出图；靠 HDMI 上层 U 盘走 ff540000 的 2-1.4，下层走 ff580000 的 3-1。下层 VBUS 依赖 GPIO0_B4，原板 DT 明确声明；旧参考驱动直接输出高电平开启，忽略旧极性标记。hdmi 测试 DTB 现声明 GPIO0_B4 active-high、固定 5V always-on regulator，并接到 usbphy0 的 vbus-supply。重启自动供电及两次只读校验通过。网口后续在用户重接网线、续租 DHCP 后恢复，双向各十秒吞吐 941/942 Mbit/s，负载 ping 20/20，硬件错误计数为 0；仍未验收长期稳定性。

远离 HDMI 上层后续验证：2-1.1.1 经两级 USB2514 Hub 接入 ff540000，480 Mbit/s，前 64 MiB 两次读取一致，exFAT 只读挂载通过。当前测试临时保持 root hub 与两级 Hub 唤醒；自动休眠后的热插拔仍待验证，本项没有修改设备树或镜像。

远离 HDMI 下层最后补测：2-1.1.2，经两级 Hub/ff540000，480 Mbit/s，64 MiB 两次直接读取哈希一致（20.4/20.2 MB/s），exFAT 只读挂载后卸载。至此四口完成只读数据测试；Hub 的自动休眠后热插拔仍未验收。

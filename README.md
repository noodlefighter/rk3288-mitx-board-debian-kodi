# RK3288 Debian SD 镜像构建工具

[简体中文 Kodi 镜像](media/zh-cn/README.md)提供开机直进 Kodi 22 和 LXDE 桌面上的 Kodi 21 两个版本。直启版在图片目录有照片时自动播放幻灯片。[板卡概况](docs/overview/rk3288-overview.html)收录了板卡照片、串口记录和早期实机验收，可离线阅读。以下记录早期 Debian 移植和硬件验收，`hardware-tests/` 是原工作区的实机档案。

> **2026-12-20 LXDE 桌面镜像上板记录。** 通过 UART + 网口进入 RAM 维护环境，完成 SD 前 4 GiB 备份、覆写、O_DIRECT 完整回读和重启；普通用户 desktop 自动登录，1024×600 桌面与应用、WM8960 录放复测通过。详见 [桌面说明](desktop/README.md) 与 [RAM 更新流程](ram-updater/README.md)。

> **已生成电脑端校验通过的最小实验镜像：** `rk3288-debian-trixie-armhf.img`，4 GiB，内核 `6.12.122+deb13-armmp`。压缩副本为约 202.7 MiB。本次版本显式开启实验 UART root 自动登录，eMMC 在 DT 中禁用。2026-12-20 用户写卡后已通过原机 SD Update 路径启动现代内核；串口、SD 根系统和双向千兆网络已验证。用户已确认 HDMI 文字出图；四个 USB-A 插口均已只读验证（Hub 自动休眠后的热插拔仍待复核），下层 VBUS 修正包含在 hwtest-v2 镜像。网口重接网线并续租 DHCP 后已恢复，双向各十秒 TCP 复测通过，详情见 `hardware-tests/README.md`；原始最小镜像保留不变。清单见 `output/`，精确范围见 `STATUS.json`。

对应 `../rdp/index.html` 的首期方案：Debian 13 trixie armhf、同版本 armmp 内核/模块/initramfs，加本板 DTB。先用可写 SD 根分区验证串口、存储和网口，再验证 HDMI/Xorg/Panfrost 与 FreeRDP。制作工具的检查结果见 `STATUS.json`。

这是一套移植和实验镜像工具。现代内核、本板 DTS 和原 U-Boot 加载现代内核已有本次串口证据；BootROM 独立 SD 冷启动仍待验收。已通过的旧内核 v4 RAM 救援结果与本次 Debian 验证分别适用。默认 DT 禁用 eMMC。打包器只处理普通文件，写卡器默认只检查目标；后续本轮仅更新了用户已烧好 SD 卡的 resource 与 FAT board.dtb，eMMC 未启用。

## 目录与现有成果

- `board/rk3288-7288mb.dtsi`：基于主线 SoC 绑定，按原机证据重建的板级连接。
- `board/rk3288-7288mb.dts`：默认串口、RK808、SD、网口和 USB Host 草案，CPU 暂限 600 MHz。
- `board/rk3288-7288mb-hdmi.dts`：本次 VOP/HDMI 与四口 USB Host 测试配置，GPU 禁用。
- `board/rk3288-7288mb-desktop.dts`：后续 HDMI/VOP/Panfrost 验证版本。
- `board/rk3288-7288mb-audio.dts`：继承 HDMI/USB 基础，启用 WM8960 HP/MIC；48 kHz 录放 PCM/DMA 已通过，模拟回环待接线。
- `audio/`：匹配内核的 codec 源码、模块、开机混音器与 PCM 验证脚本，详见 [音频适配说明](audio/README.md)。
- `board/PORTING.md`：每项接线依据、供电假设、未确认项和验收顺序。
- `config/`：Debian 包清单、板卡配置及可选自编内核 fragment。
- `rootfs-overlay/`：DHCP、串口、维护账号策略、首次启动主机身份、易失日志和 Xorg 软件渲染基线。
- `prepare.sh`：获取并记录上游 DT 材料、准备公开引导组件、编译 DTB。
- `scripts/build-rootfs.sh`：通过签名 APT 源生成干净 armhf rootfs tar，核对启动模块，重建 initramfs。
- `pack-sd.sh` / `scripts/pack-sd.py`：生成整卡镜像、清单及哈希，并调用独立校验器。
- `write-sd.sh` / `scripts/write-sd.py`：检查可移动整盘、显式写入、直接回读与弹出。
- `tests/`：合成载荷的端到端打包和写卡保护测试；测试镜像标记为 fixture，写卡器拒绝烧写。

所有 Debian 镜像从本目录生成的干净 rootfs 开始；脚本不读取 `firmware-backup/`，也不把原 Android 的 userdata 或私有整盘压缩备份加入新系统。`prepare-bootloader.py` 仅从 `sd-rescue/` 复用公开 DDR/SPL/U-Boot、许可证与公开格式打包器源码，并核对固定哈希。

## 主机环境

在项目根目录执行下文命令。本机已具备交叉编译器、dtc、mtools、现代 e2fsprogs 和 Docker；其他 Debian 构建机可安装对应依赖：

```sh
sudo apt-get install python3 python3-gi gcc libssl-dev cpp device-tree-compiler \
  u-boot-tools dosfstools mtools e2fsprogs libarchive13t64 zstd
```

`mke2fs -d rootfs.tar` 必须支持通过 libarchive 直接导入 tar；这样保留 rootfs 的数字 UID/GID、权限和链接，不需要 root/loop mount，也不会把 tar 解包到宿主文件树。`tests/test_image_tools.py` 有真实 ext4 UID/GID 检查。默认 rootfs 构建可使用 Docker，原生 Debian 环境也可安装 mmdebstrap、qemu-user-static、binfmt-support、arch-test、uidmap、initramfs-tools 后运行。跨架构时主机必须已注册 ARM binfmt，或使用原生 armhf 构建机；容器不修改主机 binfmt 注册。

## 1. 准备本板材料

```sh
prepare.sh
```

默认下载稳定树 v6.12.122 的 DT include 依赖闭包，来源和每个文件的 SHA-256 位于 `cache/linux-dt/sources.json`，随后编译五个 DTB，输出在 `build/dtb/`。源码版本由 `config/board.json` 指定，已有缓存的版本或哈希不符会报错。`build/dtb/VALIDATION.json` 只记录编译与关键结构检查，`dtbs_check_run`、`hardware_tested` 均单独记录。

引导输入为公开 U-Boot 2025.01 / SD SPL 和 rkbin 400 MHz DDR v1.12。独立冷启动尚未验证。公开厂商格式工具和其许可证/哈希位于 `cache/bootloader/`；resource_tool 是 x86-64 主机工具，其他主机需提供对应工具或在 x86-64 构建环境打包。

## 2. 生成干净 rootfs

提供维护账号的 **SSH 公钥**，或显式选择实验用串口 root 自动登录。root 与 admin 的口令均锁定，SSH 禁用口令和 root 登录；公钥 admin 是维护账号，具有 sudo 管理权限。不得将私钥交给构建器。

```sh
# 推荐用于有管理公钥的实验系统
scripts/build-rootfs.sh --docker --profile minimal \
  --admin-key /path/to/admin.pub

# 纯实验台：允许 UART ttyS2 上 root 自动登录，明确记录在构建清单
scripts/build-rootfs.sh --docker --profile minimal \
  --lab-serial-autologin
```

输出为 `build/rootfs.tar` 和 `rootfs.tar.json`。脚本拒绝覆盖已有输出；做新版本时用 `--output build/rootfs-new.tar`。原生 mmdebstrap 构建去掉 `--docker`，非 root 使用其 user namespace 模式，root 使用 root 模式。Docker 构建仅绑定本目录，无需 `--privileged`；服务由 mmdebstrap 的 policy-rc.d 阻止在构建期间启动。

默认最小包包含 systemd、networkd/resolved、时间同步、armmp 内核、initramfs-tools、SSH、ethtool、iperf3、USB 工具和维护工具。`--profile desktop` 额外安装 LXDE、Xorg、LightDM、面板、文件管理器、终端、文本编辑器、中文字体、FreeRDP 3、Mesa 与 DRM/V4L/音频检查工具；desktop profile 现在使用 LXDE，实验版启用 LightDM 自动登录普通用户 desktop；该账号没有 sudo 规则，UART root 自动登录仍由显式 lab 选项控制。RDP 凭据界面、受管服务器配置和课堂管理应用不属于当前板级启动准备。

每次 rootfs 构建执行这些步骤：

1. 从 trixie、updates 和 security 签名源解析 armhf 依赖，使用原生执行或已配置的 QEMU binfmt 完成包配置。
2. 从 `/boot/vmlinuz-*-armmp` 确定唯一内核版本，核对 RK808、固定稳压器、MMC/DW MMC、I²C 和 ext4 配置。
3. 对编为模块的启动驱动运行 modinfo，将匹配版本的模块及依赖装入 initramfs；设置 MODULES=list、gzip 并重新生成 initrd。
4. 保存精确包版本、kernel-release、early-modules 和 lsinitramfs 文件列表。镜像打包会检查 rootfs tar 的哈希和版本，不使用原页面的部分下载内核包。
5. 清空 machine-id、移除构建时 SSH 主机密钥；首次启动生成每板独立身份。有线接口在启动和恢复链路后由 systemd-networkd 自动申请 DHCP；断链时移除旧租约的地址和路由，DHCPv4 使用网卡 MAC 作为客户端标识。日志保存在有限大小的 RAM 日志目录，不配置 swap。

网络慢或容器直连受限时，可使用可选本地抓取器：

```sh
python3 scripts/apt-relay.py --mirror https://mirrors.ustc.edu.cn -- \
  scripts/build-rootfs.sh --docker --profile minimal --lab-serial-autologin
```

它只监听本机 loopback，将允许的 Debian URI 通过构建机正常校验的 HTTPS 获取，缓存未改动的内容；APT 仍独立核对 Debian 签名和包哈希。命令结束即关闭服务。最终 rootfs 使用正常官方 HTTPS 软件源，不依赖此本地服务。直接访问官方源正常时无需该工具。

## 3. 将 DT 与已安装内核版本对齐

默认 DT 源为 v6.12.122。若 rootfs 清单中的版本是同一上游版本，可直接使用已生成 DTB。若 APT 选出了其他版本，按清单重取 **同版本** DT 源并重新编译：

```sh
# 例如 rootfs.kernel_release 为 6.12.122+deb13-armmp：
python3 scripts/prepare-sources.py --tag v6.12.122 \
  --output cache/linux-dt-6.12.122
scripts/build-dtb.sh cache/linux-dt-6.12.122 build/dtb
```

打包器会核对 DTB 哈希、准备记录的 source tag 和 rootfs 中的内核版本。`rdp/armmp-6.12.117.config.txt` 仅作历史配置参考，不是可安装内核或模块。

## 4. 打包 SD 镜像

```sh
pack-sd.sh --rootfs build/rootfs.tar \
  --dtb build/dtb/rk3288-7288mb.dtb \
  --output output/rk3288-debian-trixie-armhf.img --size-mib 4096
```

默认 4 GiB，可按目标介质指定更大容量。建议实验使用 16 GB 以上耐写 SD；写卡器会核对实际容量是否足够。输出包括 `.img`、`.img.json`、`.img.sha256` 和 `.img.json.validation.json`。打包过程不打开块设备，不挂载宿主文件系统，不更新原 eMMC。

| 物理位置 | 内容 |
|---|---|
| LBA 64 / 32 KiB 起 | 公开 DDR / IDB / SD SPL |
| 4–8 MiB | dual 模式的四副本 PARM；只覆盖容器的未用填充 |
| 8 MiB 起 | 公开 U-Boot 主程序 |
| 12–16 MiB | 空 SD misc |
| 16–32 MiB | 用本板现代 DTB 新建的 resource，不含原机 logo/data |
| 32–48 MiB | 现代内核的 KRNL 格式副本 |
| 48–80 / 80–112 / 112–144 MiB | 厂商兼容的同一 kernel+initramfs boot/recovery/backup 镜像 |
| 192–512 MiB | 第 1 分区 FAT32 / RKDEBBOOT：zImage、initrd、board.dtb、boot.scr、构建信息 |
| 512 MiB 至镜像末尾 | 第 2 分区 ext4 / RKDEBROOT：干净 Debian 根系统 |

root= 使用本次随机 MBR disk ID 派生的 **PARTUUID-02**，同时写入 boot.scr、厂商 PARM 和 ext4 的 fstab，不硬编码 mmcblk 编号。eMMC 在所选 DTB 中必须 disabled。内核、initrd、模块来自同一 rootfs，不混用其他版本模块。boot.scr 仅在 RAM 设置变量，不调用 saveenv。

默认 `--boot-route dual` 同时准备两条实验路径：原机 2014.10 U-Boot 的 SD Update 厂商封装，以及 SD SPL/U-Boot 的 FAT boot.scr。已验证的 v4 仅覆盖旧内核救援；本次已验证现代内核走原机 SD Update 路径；独立 SPL/U-Boot 路径仍需验收。`--boot-route mainline` 仅保留公开 SD 引导链和标准 FAT/ext4，不放厂商 raw 镜像；有效 eMMC 引导优先级仍可能影响选卡。

现代 ramdisk 按四字节补齐，厂商 boot 页为 16 KiB；若 kernel+initramfs 超过 32 MiB，打包器会拒绝 dual 模式，需核对早期模块或改用 mainline 路径。独立 U-Boot 的 RAM 加载范围为 kernel 0x02000000（最大 32 MiB）、initrd 0x08000000（最大 96 MiB）、DTB 0x0f000000（最大 4 MiB），脚本检查区域尺寸。原机 U-Boot 会自行重定位厂商镜像，实际地址以上板日志为准。

打包 Debian `7.3.4-1~bpo13+1` armmp 时，[IOMMU 修复脚本](scripts/fix_iommu_oas.py) 仅对匹配原始 SHA-256 的 zImage 生效。Panfrost 提交 40 位输出地址宽度时，`arm_lpae_map_pages` 会在 32 位 ARM 上跳过越界移位，保留较窄地址的检查和 UBSAN。打包器将修正版写入 FAT 和厂商引导区。2026-12-26 上板时，仅更新主启动槽及独立内核区后仍能复现警告，统一更新三个启动槽后重启和播放均未再出现。实际选中的槽位尚未单独确认。

```sh
python3 scripts/verify-sd.py \
  --manifest output/rk3288-debian-trixie-armhf.img.json
```

校验器检查整镜像哈希、MBR 分区边界和 PARTUUID、FAT 文件内容、ext4 UUID 与分区哈希，以及厂商 raw 区域、PARM CRC/副本和 boot 头部对齐。打包时另对 ext4 运行 e2fsck，只读验证后才生成交付清单。

可选压缩：

```sh
zstd -T2 -3 output/rk3288-debian-trixie-armhf.img \
  -o output/rk3288-debian-trixie-armhf.img.zst
```

## 5. 检查、烧写和回读

先仅检查，替换实际设备名：

```sh
write-sd.sh --manifest output/rk3288-debian-trixie-armhf.img.json \
  --device /dev/sda
```

核对输出的 `identity`、`diskseq`、容量、型号和分区状态。脚本只接受 removable 的 USB/MMC **整盘**；拒绝已挂载、活动 swap、device-mapper/RAID holders、只读和容量不足的设备，拒绝普通文件和分区节点。显式写入：

```sh
write-sd.sh --manifest output/rk3288-debian-trixie-armhf.img.json \
  --device /dev/sda --expected-id '检查输出中的完整 identity' --diskseq 当前数值 --execute
```

非 root 通过 PyGObject/GIO 调用 UDisks2，可能需要桌面系统认证；root 使用直接独占磁盘 FD。授权完成后重新检查身份、diskseq、容量和挂载状态，防止等待期间换盘。写完 fsync，用 O_DIRECT 回读整个镜像范围并比较 SHA-256；保存已写字节、结果和时间，再通过 UDisks2 弹出。`--verify-only` 只回读，`--no-eject` 保留设备连接。记录在 `output/write-records/`。不要把之前插拔的 diskseq 复制到新一次写入。

## 6. 上板验收

接 UART 115200 8N1，板子断电后插卡上电。现代内核预期为 ttyS2；保存从 DDR/U-Boot 到 Debian 登录界面的完整日志，确认内核命令行含当前 PARTUUID，根目录来自 SD，eMMC 未出现。首先执行 `check-rk3288`，核对电源、SD、网卡与模块，再做双向网络测试。

HDMI 单独验证可用 hdmi DTB 与 minimal rootfs，板端安装 libdrm-tests；GPU/桌面阶段再选 desktop DTB 和 desktop rootfs：先用 modetest 验证 KMS/EDID，Xorg modesetting + AccelMethod=none 从 720p 开始；本地 X 会话 `glxinfo -B` 确认 Panfrost 后再调整加速。Hantro 存在或 GPU 渲染成功不能证明 FreeRDP 使用 VPU 硬解。audio profile 已启用 WM8960 HP/MIC 的软件通道，48 kHz 独立播放、采集和同时录放通过，模拟回环待接线。无线仍禁用。

当前为可写 SD 实验系统。SquashFS/tmpfs Overlay、每席注册、RDP 登录程序、只读生产系统与 A/B 自动回退在硬件启动验收后实现；本脚本不宣称这些生产功能已完成。完整 dtbs_check、独立冷启动、原盘实际还原及恢复后开机仍需单独验收。

## 检查入口

```sh
python3 -m py_compile scripts/*.py
bash -n *.sh scripts/*.sh
python3 tests/test_image_tools.py
```

真实构建结果与测试范围在 STATUS.json、`build/dtb/VALIDATION.json`、rootfs 清单和镜像验证 JSON 中分别记录。合成测试不等于 Debian 上板成功。

## 依据

- 本项目 `../rdp/index.html`、`../sd-rescue/assets/board-original.dts`、原 UART 证据与 `../sd-rescue/output-v4/BOARD-TEST.json`。
- [Debian armmp](https://packages.debian.org/trixie/linux-image-armmp)、[mmdebstrap](https://manpages.debian.org/trixie/mmdebstrap/mmdebstrap.1.en.html)。
- [Linux 稳定树](https://github.com/gregkh/linux/tree/v6.12.122/arch/arm/boot/dts/rockchip)、[USTC Debian 镜像说明](https://mirrors.ustc.edu.cn/help/debian.html)。


## WM8960 HP/MIC 音频测试镜像

`audio` profile 从干净 Debian rootfs 构建，增加 alsa-utils、匹配的 WM8960 模块与默认 HP/MIC 混音器服务。使用 `rk3288-7288mb-audio.dtb`，eMMC/GPU 禁用；详细来源、时钟、默认电平、实测证据和回退见 [audio/README.md](audio/README.md)。当前音频版本不使用原 minimal rootfs 直接打包，否则会缺少 codec 模块和用户态工具。

```sh
python3 scripts/apt-relay.py --mirror https://mirrors.ustc.edu.cn -- \
  scripts/build-rootfs.sh --docker --profile audio \
  --output build/rootfs-audio-new.tar --lab-serial-autologin
pack-sd.sh --rootfs build/rootfs-audio-new.tar \
  --dtb build/dtb/rk3288-7288mb-audio.dtb \
  --output output/rk3288-debian-trixie-armhf-audio-new.img
```

已有 Docker builder 默认复用，Dockerfile 修改后设置 `REBUILD_BUILDER=1` 重建；mmdebstrap 临时根系统使用工作区 `build/mmdebstrap-tmp/`。


## LXDE 桌面 SD 镜像

新版 [LXDE SD 镜像](output/rk3288-debian-trixie-armhf-lxde-usbfix.img) 和 [压缩版](output/rk3288-debian-trixie-armhf-lxde-usbfix.img.zst) 已集成 USB 热插拔修正及 LXDE 设备树修正。从新版镜像中读回的 USB 规则和设备树与已在板端部署的版本一致。

桌面与账号、构建和验收见 [desktop/README.md](desktop/README.md)。通过 UART + 网口将板上 SD 切换至 RAM 维护环境、备份、写入与完整回读的流程见 [ram-updater/README.md](ram-updater/README.md)。实际结果以 `hardware-tests/DESKTOP-LATEST` 指向的 `RESULTS.json` 为准。

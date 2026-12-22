# 串口 + 网口：板上 SD 的 RAM 维护更新

本流程用于已经能从实验 SD 启动 Debian、可以通过 UART 控制的这块 RK3288 板。无需把 SD 卡拔回电脑。维护内核仍由现有 U-Boot 的 SD Update 路径加载；不据此宣称引导链完全损坏后也能独立救援。

## 更新流程

1. 电脑构建并校验桌面整卡镜像，压缩为 zstd。保留原镜像与精确构建清单。
2. 在原 SD 系统中核对 SD 类型、CID、容量、根 PARTUUID、当前三个 boot slot 的哈希和新维护镜像哈希。仅将 48/80/112 MiB 的三个 32 MiB 引导区替换为维护镜像，保留现有根文件系统和 FAT 内容，另保存原引导镜像备份。
3. 通过串口执行正常重启。维护系统从 RAM initramfs 运行，使用同版本 Debian 模块加载 SD 与千兆网口；不挂载 SD 文件系统，先将 SD 设为软件只读。
4. `ram-sd-guard` 核对 RAM 根文件系统、当前 boot-id 标记、SD CID/容量、所有目标分区无挂载、无 swap、eMMC 没有枚举。
5. `ram-sd-backup` 读取将被覆盖的前 4 GiB，在 RAM 压缩后通过网口上传电脑。电脑完整解码、核对原 MBR 和维护 boot slot，补回预先保存的正常 boot slot，生成可还原的压缩备份并再次核对完整解码哈希。备份保存后才提供 `backup-ready.txt`。
6. 下载桌面压缩镜像到 RAM，校验压缩 SHA-256 与完整解码 SHA-256。`ram-sd-install` 默认只验证，显式 `--execute` 才写入；执行前再次检查目标身份和未挂载状态，并要求备份已保存/验证。
7. 写入前 4 GiB，fsync / flush 后 O_DIRECT 完整回读同一范围并核对镜像哈希，随后从串口执行 `reboot -f`。
8. 检查新根 PARTUUID、设备树、网络、LightDM/LXDE 会话、应用和图像截图。

写入只涉及这张 SD；eMMC 在维护与桌面 DT 中均禁用。SD 后半段未分区空间不在 4 GiB 更新范围内。整卡更新不是掉电原子操作；中途断电后的恢复仍依赖已有启动链和另行写卡能力，不宣称 A/B 自动回退。

## 本板身份与网络

- SD CID：`035344534130384780d89653ac016279`，类型 SD，容量 `7,948,206,080` 字节。
- 当前维护工具针对 `/dev/mmcblk0` 和上述唯一卡；不得直接套用到另一张卡。
- 电脑 `192.168.201.248`，临时传输端口 8771；本次 BusyBox DHCP 分配 `192.168.201.239`。
- DHCP 客户端标识和新系统 machine-id 变化可能造成 IP 改变，应以 UART 输出为准。临时服务的 `--board-ip` 必须匹配实际地址。

## 工具与构建

`build-tools.sh` 使用固定哈希的 BusyBox 1.36.1 源码与 `configs/busybox.config` 交叉编译静态工具，复用经过哈希核对的静态 Zstandard 1.5.7。BusyBox 需启用普通 modprobe，并明确配置 `/lib/modules` 与 `modules.dep`；不使用强制加载或模块策略改动。

`scripts/build-ram-updater.py` 从经过哈希验证的干净 Debian rootfs 提取同版本 zImage、存储/PMIC/以太网驱动依赖闭包，解压模块并生成 depmod 索引，再生成 newc/gzip initramfs 和公开 SDK 格式的维护 boot 镜像。根目录只在 RAM 运行，没有自动刷写操作。

```bash
ram-updater/build-tools.sh build/ram-tools-new
python3 scripts/build-ram-updater.py \
  --rootfs build/rootfs-audio.tar \
  --busybox build/ram-tools-new/busybox/busybox \
  --zstd build/ram-tools-new/zstd \
  --original-boot /path/to/verified-original-32MiB-boot.img \
  --output build/ram-maintenance-new
```

原 boot 镜像作为离线串口恢复材料嵌入 initramfs。只在维护镜像总长能装进 32 MiB boot slot 时构建成功。`BUILD.json` 记录版本、模块清单、工具与镜像哈希；新版本必须先验收 RAM 启动与自动联网。

## 阶段脚本

- `scripts/stage-ram-updater.sh`：原 Debian SD 根环境的预检与有界引导区更新，默认检查，`--execute` 写入。
- `scripts/serve-sd-update.py`：绑定指定 LAN 地址、限制一个实际板端 IP 和固定文件名的临时 HTTP 传输服务。上传要求长度和 SHA-256 一致，拒绝覆盖已有备份。
- `scripts/uart-long-command.py`：串口下发短命令、持续记录原始字节、进度、退出状态与时间。交互命令限制 850 字节，较长逻辑通过网络传脚本。
- `scripts/uart-reboot-capture.py`：记录新内核启动，等待新系统的指定就绪标志。
- `scripts/verify-sd-backup.py`：仅处理电脑普通文件，验证和重建可还原备份，不打开块设备。
- `rootfs/usr/sbin/ram-sd-install`：RAM 环境中的验证、写入和完整直接回读。

安装命令参数必须来自已经校验的镜像清单：

```sh
ram-sd-install /run/desktop.img.zst COMPRESSED_SHA256 RAW_IMAGE_SHA256 4294967296 --execute
# 仅在 SD_IMAGE_INSTALL_AND_READBACK_PASS 后执行
reboot -f
```

## 备份与离线回退

电脑备份在 `local-backups/` 私有目录，可能包含旧系统 SSH 主机密钥和用户文件；不加入报告 ZIP、公开交付物或新 Debian rootfs。

在完整镜像覆写之前，`ram-restore-boot --execute` 能用 initramfs 内嵌的原 boot 镜像恢复三个 SD 引导区，校验通过后 `reboot -f` 返回原根系统。完整覆写之后，这个命令只能恢复引导区，不能恢复被改写的根分区；应使用前述电脑完整备份恢复目标范围。

本次验收记录与结果由 `hardware-tests/DESKTOP-LATEST` 指向。报告展示最终配置和验收证据，原始过程日志保留在本地会话目录中。

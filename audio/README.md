# WM8960：HP 输出 / MICIN 输入

2026-12-25 在本板 Debian 13、`7.3.4+deb13-armmp` 上实测耳机输出接回 MICIN，48 kHz 双声道回环通过。默认 ALSA 设备通过 `/etc/asound.conf` 将应用的 PCM 转成双声道 S32_LE。用 16 位输入经 `default` 录放，左声道 1 kHz 和右声道 1.5 kHz 分别测得 −44.9 和 −45.3 dBFS，关闭 HP Switch 后两路测试音消失。硬件直连 `hw:RK3288WM8960,0` 时请使用 S32_LE，S16_LE 直连虽然能启动 DMA，但这次没有录到测试音。以下 2026-12-20 的记录对应旧版内核和静音测试。

2026-12-20，已在本板 Debian 13 armhf / `6.12.122+deb13-armmp` 上注册声卡 `RK3288WM8960`，通过独立播放、独立采集及同时录放的 PCM/DMA 测试。最终配置重启后自动生效。模拟 HP→MICIN 回环、插座的左右声道映射、频响、失真及底噪仍等待接线测试；J505/F26 的模拟网络归属没有因此得到确认。

## 接线依据与配置

| 项目 | 本板配置与依据 |
|---|---|
| Codec 控制 | 原 `board-original.dtb` 的 I2C2 / `ff660000`，地址 `0x1a`；新绑定为 `wlf,wm8960`，实际绑定 `2-001a` |
| 数字音频 | 原机 `ff890000` I2S0；CPU 提供 BCLK、LRCLK，WM8960 为从端 |
| 引脚 | GPIO6_A0 BCLK、A1 LRCK_RX、A2 LRCK_TX、A3 SDI、A4 SDO0、B0 MCLK，使用主线 `i2s0_bus` |
| 首版时钟 | 固定 48,000 Hz，MCLK 12,288,000 Hz，MCLK/Fs=256；已实测 S16_LE 双声道，其他格式/采样率未作为验收范围 |
| HP 路径 | DAC → 左右 Output Mixer → LOUT1/ROUT1 PGA → HP_L/HP_R → HP widget |
| MIC 路径 | MICIN → LINPUT1/RINPUT1 → Boost/Input Mixer → ADC；原系统 `11_audio` 的 tinymix 同样启用这两个输入，关闭 INPUT2/3。该配置线索不等于插座走线实测 |
| MICB | 录音时由 DAPM 开启麦克风偏置；空闲时自动电源管理 |
| 扬声器 | 单独的 Speaker widget/switch 关闭；同时录放时两个 Speaker Output 的 DAPM 状态均为 Off |
| 耳麦检测 | 本版不使用未经复测的检测 GPIO 自动切换；HP/MICIN 可由 mixer pin switch 明确开启 |
| 供电 | 原 DT 没有给出可确认的五路 codec supply 映射。保留当前已供电条件，驱动使用 dummy regulator；未猜测 PMIC 电源连接，电源管理/休眠不属于本次验收 |

音频 DT `../board/rk3288-7288mb-audio.dts` 包含经过验证的 HDMI/USB Host 配置。eMMC、GPU、SDIO 仍禁用。

## 驱动与自动配置

Debian 该版 armmp 未设置 `CONFIG_SND_SOC_WM8960`。本次从 Linux 稳定树 **v6.12.122** 获取未改动的 `wm8960.c` / `wm8960.h`，用板端同版本 Debian headers / Module.symvers、GCC 14.2.0-19 编译外部 GPL 模块。来源、固定哈希与许可证位于 `sources/`；模块信息位于 `MODULE.json`。

```sh
# 在运行相同内核的 ARM 板端执行；需要 gcc、make 和匹配 headers。
./build-module.sh
./install-module.sh ./build-6.12.122+deb13-armmp/snd-soc-wm8960.ko
```

模块安装在 `/lib/modules/6.12.122+deb13-armmp/updates/`，经过 depmod 后由设备树/udev 自动加载。普通 modprobe 已成功加载；现有 Debian 策略会为外部、未签名模块记录 taint，没有使用强制加载、修改版本校验或更改策略。升级内核时必须重新用匹配源码与 headers 构建，不能直接复用旧模块。

`rootfs-overlay/` 提供 `rk3288-wm8960.service` 和 `/usr/local/sbin/rk3288-wm8960-setup`：等候声卡出现，设 HP/MICIN On、Speaker Off、HP=-30 dB、ADC 与输入 PGA=0 dB、mic boost=0 dB，关闭 ALC、Noise Gate、3D 与模拟旁路。此实验配置每次启动应用这些固定初值；改变后可再次执行 setup 恢复。

## 已完成的实机验证

原始 UART 字节、命令、时间和结果在 `../hardware-tests/audio-20261220-163319/`，汇总见 `RESULTS.json`。报告只引用成功的最终配置与验收记录。

- `15-final-audio-state`：重启后声卡、模块、启动服务及默认 mixer 均正常；只枚举 SD，eMMC disabled；SD resource 直接回读匹配最终哈希。
- `16-final-pcm-validation`：3 秒静音播放、3 秒独立采集和 8 秒静音播放+同时采集；ALSA 均正常退出，日志无 underrun/overrun；录放 hw_ptr 持续前进。
- 同时录放期间 HP_L/HP_R、左右 ADC、MICB 为 On，两路 Speaker Output 为 Off；I2S 和 MCLK 输出均启用，频率 12.288 MHz。
- 8 秒采集数据为 1,536,000 字节，即 384,000 帧 × 2 声道 × 2 字节。只保存统计结果，短时原始采样已删除。无外部测试信号，因此非零 ADC 样本不能作为插座传输或信噪比测量。
- `17-final-health`：录放结束设备关闭、无 deferred probe、无 failed unit，网口 ping 3/3，HDMI connected/enabled。

重复软件通道验证：

```sh
sudo /usr/local/sbin/rk3288-wm8960-setup
sudo bash /path/to/test-pcm.sh
```

直接 ALSA 设备名为 `hw:RK3288WM8960,0`，后续回环测试请明确使用这个设备及 48 kHz / S16_LE / 双声道，避免测试到 HDMI 或默认设备的重采样通路。本次尚未播放测试音，也没有执行物理回环验收。

## 干净 SD 镜像

构建器增加 `audio` profile，从正常签名 APT 安装 alsa-utils，并装入已核对哈希和 vermagic 的模块与初始化服务。若解析到其他内核版本，会因找不到匹配模块或版本检查失败而停止。不会复制实验 SD 上的 root 目录、SSH 主机密钥、采集数据、构建工具或原 Android 私有分区。

在工程根目录执行：

```sh
scripts/build-dtb.sh
python3 scripts/apt-relay.py --mirror https://mirrors.ustc.edu.cn -- \
  scripts/build-rootfs.sh --docker --profile audio \
  --output build/rootfs-audio-new.tar --lab-serial-autologin
pack-sd.sh --rootfs build/rootfs-audio-new.tar \
  --dtb build/dtb/rk3288-7288mb-audio.dtb \
  --output output/rk3288-debian-trixie-armhf-audio-new.img
```

构建器复用已有 Docker builder；Dockerfile 变化后使用 `REBUILD_BUILDER=1` 显式重建。mmdebstrap 临时目录放在 `build/mmdebstrap-tmp/`，避免占用宿主根分区。

整卡写入继续使用 `../write-sd.sh` 的检查 → 设备身份核对 → `--execute` → 完整直接回读流程；参考 `../README.md`。本次板端验证使用原实验 SD 的根分区 PARTUUID `5c9db592-02` 加音频模块/配置，并非将新打包的整卡镜像再次烧写验收。

## SD 更新与回退材料

原机 U-Boot 实际从 SD 原始 resource 区（16–32 MiB）取 DTB，因此同时更新该区和 FAT `board.dtb`，写后按固定长度直接回读。更新脚本核对了 SD 类型、CID、当前根分区 PARTUUID 和新旧材料哈希。

音频更新前的已验证 HDMI/USB 配置备份为板端 `/root/hardware-test-backup/before-audio-resource.bin` 与 `before-audio-board.dtb`，电脑端副本在 `../build/audio-transfer/`：

- resource：`9e268c4cb46e589b9f190fe0ac45dc0a62c5bc3337ab63976d9e7eaa4cd2a26a`
- DTB：`1ab6e25f6b207101aab0c17bfbeb81d285d568b60177436bb5d3ff8c3b759350`

最终音频 DTB：`76c0a4c00e605eccf4d89ba716a233a174bb90f6390dad977dca36e5ce1dd857`；resource 区：`099f71c53f46ea5915dd4e2f20fa7055f154d09e96e6bb3a3297ba22bc7d1767`。若恢复旧 DT，还应停用 `rk3288-wm8960.service`，因旧 DT 不提供声卡。回退方法沿用 `../hardware-tests/README.md` 的 SD 身份保护、FAT 与原始区同步恢复流程，选用上述 before-audio 两个文件。


已交付的音频整卡镜像是 `../output/rk3288-debian-trixie-armhf-audio.img`，压缩副本 `.img.zst`；清单和压缩校验见 output 目录。本次已从干净 rootfs 实际构建并完成电脑端校验，不只是预留打包命令。

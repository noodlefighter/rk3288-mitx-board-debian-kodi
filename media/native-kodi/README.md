# RK3288 原生 Kodi 播放

[SD 镜像](../../output/rk3288-debian-trixie-armhf-kodi-native.img.zst) 从本板的 Debian 13 系统直接启动独立的 Kodi 22 会话。它保留已实测的 7.3.4 板级内核和 7288MB 设备树。Kodi 和 FFmpeg 来自最后一批官方 RK3288 LibreELEC 13 测试构建的只读 `SYSTEM` 文件。FFmpeg 使用 V4L2 Request，Kodi 通过 GBM/DRM PRIME 选择视频与界面平面。

界面配置写入 `/opt/rk3288-native-kodi/storage/.kodi`。镜像使用干净的 Kodi 配置，可以通过“视频 → 文件 → 添加视频”添加 SMB 共享。在 Kodi 首页点左上角电源图标，或按键盘 `S`，选择“退出”回到 LXDE。重启后照常进入原生 Kodi。要把开机默认界面改为 Debian 桌面，可运行下面两条命令。

```sh
systemctl disable --now rk3288-native-kodi.service
systemctl enable --now lightdm.service
```

要重新设置为直接启动 Kodi，先停用 LightDM，再启用原生 Kodi 服务。

```sh
systemctl disable --now lightdm.service
systemctl enable --now rk3288-native-kodi.service
```

## 重建

[来源清单](source.json) 固定官方构建的下载地址和两个 SHA-256 值。下载并核对原始镜像后，从它的 FAT 分区提取 `SYSTEM`。运行 `build-rootfs.sh /path/to/SYSTEM`，以已有的 `rootfs-media-main10.tar` 为基础生成 `rootfs-native-kodi.tar`，再用本项目的 `pack-sd.sh` 和 `rk3288-7288mb-media.dtb` 打包。

LibreELEC 13 的正式发行线已停止维护 RK3288。当前镜像固定使用 2026-10-20 的构建，板级启动和存储适配由本项目提供。 [LibreELEC 13 发布说明](https://libreelec.tv/2026/11/21/libreelec-piers-13-0-beta1/)

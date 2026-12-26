# RK3288 Debian Kodi 镜像

镜像基于 Debian 13 armhf/LXDE，使用 `7.3.4+deb13-armmp`、本板的 Panfrost 配置和上游 RK3288 HEVC 设备树。H.264 由 Hantro 解码，H.265 由独立的 Rockchip VDEC 解码。模拟音频模块按本内核 ABI 从 v7.3.4 的 WM8960 源码构建。

## 使用

从 LXDE 应用菜单打开 Kodi，将电影目录或 SMB 共享添加到“视频 → 文件”。常见容器默认从 Kodi 启动 **RK3288 Hardware Player**。该播放器以 GStreamer 连接 V4L2 stateless 解码器与 Panfrost，播放结束后返回 Kodi。SMB 共享通过桌面会话的 GVfs 读取，优先使用 Kodi 已保存的对应共享登录信息，也可在挂载时输入。空格暂停，左右键跳转 10 秒，Esc 返回。其他来源仍可通过 Kodi 自带播放器打开，也可用“播放方式”手动选择播放器。

Kodi 的资料库、刮削和菜单沿用 Debian 的 Kodi 软件包。外部播放规则位于 `~/.kodi/userdata/playercorefactory.xml`。移除该规则即可恢复 Kodi 默认播放选择；Kodi 自带播放器的硬解能力需单独验证。此配置不包含用户的媒体库、流媒体账号或网络共享凭据。

## 文件和构建

- `packages.txt` 保存媒体包清单。构建从经过验证的 LXDE USB 修正版 rootfs 模板开始。
- `build-rootfs.sh` 使用 Debian 签名索引把 Kodi 和 GStreamer 装进镜像根目录，并接收已核对的同 ABI 内核包目录。
- `finalize-rootfs.sh` 安装同 ABI 的 WM8960 和 Hantro 模块，生成 initramfs 和 rootfs 清单。H.264 参考帧的查找以缓冲区是否存在为准，允许有效的 DMA 地址为零。
- 设备树使用 `build-dtb.sh` 和 Linux stable `v7.3.4` 的 include 源，选择 `rk3288-7288mb-media.dtb` 打包。
- 老版 U-Boot 从 SD 的 raw boot/resource 区启动。更换内核需重新包装 zImage、initramfs、匹配的模块和 DTB。板上 eMMC 在镜像设备树中禁用。

## 实机检查

2026-12-26 在板上复测 H.264 1080p23.976。更新 Hantro 模块并重启后，Kodi 自带 FFmpeg 的独立硬解测试中，135 帧亮度数据全部与软件解码一致。Kodi 从 SMB 播放同一片源，跳到约 47 秒时抽取的 13 个硬解缓冲区也全部匹配。可用 `modinfo -n hantro_vpu` 确认模块来自 `/lib/modules/$(uname -r)/updates/`。

查看 `media-ctl -p`、`v4l2-ctl --list-devices` 和 `gst-inspect-1.0 v4l2slh265dec`。对于 1080p30 8-bit HEVC，实际播放时核对 `/proc/interrupts` 中 `ff9c0000.video-codec` 的中断增长和显示帧率，并检查内核中的 IOMMU fault、解码超时。Kodi 点播同一文件时确认它启动了预期的外部播放器并产生同样的硬解中断。使用 [上次的样片](../hardware-tests/video-20261221-134127.MVy4KN/h265.mp4)。

[Kodi 外部播放器文档](https://kodi.wiki/view/External_players) · [GStreamer HEVC 解码器](https://gstreamer.freedesktop.org/documentation/v4l2codecs/v4l2slh265dec.html)

## Hantro 模块

在仓库根目录执行以下命令，再运行 `media/finalize-rootfs.sh`。需要对应内核的 Debian armmp 头文件、`Module.symvers`、可在构建机运行的 Kbuild 工具和 ARM 交叉编译器。

```sh
media/hantro/build.sh /path/to/linux-7.3.4/drivers/media/platform/verisilicon \
  /path/to/linux-headers-7.3.4+deb13-armmp build/hevc-kodi/hantro
```

## Main10 镜像

新版 [Kodi Main10 镜像](../output/rk3288-debian-trixie-armhf-kodi-codec-fixes.img.zst) 通过同一个 Kodi 外部播放器处理本地和 SMB 上的 10-bit HEVC。板端使用 1.26.2 的 V4L2 插件，回移 GStreamer 1.28.4 对右侧和底部裁剪的修复。NV15 DMA-BUF 保持原有行距，经 EGL 导入，由 Mali GLES 按协商的可见尺寸解包并生成桌面 RGB 画面。逐行 H.264 和 8-bit HEVC 使用 GStreamer 的 GL 显示路径，补丁限定在该外部播放器使用的插件目录。 [GStreamer 1.28.4 HEVC 实现](https://github.com/GStreamer/gstreamer/blob/1.28.4/subprojects/gst-plugins-bad/sys/v4l2codecs/gstv4l2codech265dec.c)

要重建组件，给 `main10/build.sh` 传入 GStreamer 1.26.2 的 `sys/v4l2codecs`、含 `gst/codecs` 的 `gst-libs`、解包的 Debian armhf 开发头文件目录、媒体根文件系统，以及输出目录 `build/hevc-kodi/main10`。随后执行 `finalize-rootfs.sh --main10`，使用 `rootfs-media-main10.tar` 打包。

H.264 的 4K 路径使用 Hantro 原生 NV12。1080i 由驱动硬解后经 Mali 按场插值为逐行画面。Main10 的左侧和顶部裁剪随 NV15 缓冲交给 Mali，保留硬解缓冲原有行距。HDR10 的 BT.2020/PQ 输入在显示时做色调映射并转换为 SDR sRGB。

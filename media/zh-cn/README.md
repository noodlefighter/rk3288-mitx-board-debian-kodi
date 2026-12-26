# 简体中文 Kodi SD 镜像

`native` 开机进入原有的 Kodi 22 GBM 会话，保留 DRM PRIME 播放。`desktop` 开机进入 LXDE，从应用菜单打开 Kodi 21，保留 Main10 本地和 SMB 外部播放规则。两个版本的 Debian 和 Kodi 默认使用简体中文。LXDE 可用 Ctrl+空格切换 Fcitx5 拼音，Kodi 屏幕键盘可切换到中文拼音布局。

[直启轮播版 SD 镜像](../../output/rk3288-debian-trixie-armhf-kodi-native-zh-cn-slideshow.img.zst) 预装 Kodi 幻灯片屏保。在 LXDE 用户 `desktop` 的主目录下创建小写 `pictures`（`/home/desktop/pictures`），放入 JPG、PNG 等图片后重启即可全屏循环播放。也可以用 Kodi 自己的主目录 `/opt/rk3288-native-kodi/storage/pictures`，两处都存在时使用 `/home/desktop/pictures`。没有图片时启动进入 Kodi 首页。按任意键退出轮播后，在「设置 → 界面 → 屏幕保护程序 → 设置」可以调整每张图的停留时间、转场、随机顺序及子目录，选「预览」立即试播。

电影和剧集分别使用 Kodi 自带的 TMDB Python 刮削器，默认请求 `zh-CN`。电影源还可选择开眼电影网，返回繁体中文资料。本地 NFO 可用于离线建库。开眼搜索端点与 TMDB 官网从构建机可达，开眼插件还引用了本次未能连通的旧详情域名。站点的可用性取决于设备所在网络。豆瓣官方刮削器使用的旧搜索接口实测返回 403。 [开眼电影网插件](https://kodi.tv/addons/omega/metadata.atmovies.com.tw/) · [TMDB 设置说明](https://kodi.wiki/view/Add-on%3AThe_Movie_Database)

Kodi 官方仓库提供的游戏二进制没有 Linux ARMv7 桌面构建。桌面版安装 Debian trixie armhf 提供的全部三个 bsnes-mercury 变体、Libretro 包装器和手柄插件。直启版使用 LibreELEC ARMv7 的官方 12.80.8 插件索引。随原运行时配置的 12.80.7 索引已返回 404。预装项目和版本见 [插件锁定清单](addons.lock.json)。锁清单包含运行所需的手柄映射。部分游戏需要由用户提供 BIOS 或内容文件，性能因核心和游戏而异。 [Kodi 游戏支持](https://kodi.wiki/view/Game_management) · [LibreELEC ARMv7 官方索引](https://addons.libreelec.tv/12.80.8/ARMv7/arm/)

直启版预装 79 个核心。ARM 运行时加载检查中，MAME 2000、Mr.Boom、Mupen64Plus-Next、PicoDrive、UAE4ARM、YabaSanshiro 要求可执行栈并被拒绝，ScummVM 缺少运行时符号 `NeAACDecGetCurrentConfiguration`。这七个核心未纳入镜像。当前固件已用 ARM 用户态模拟检查插件库加载，仍需在板上验证实际游戏。

## 从现有构建输入生成镜像

在 Git 仓库根目录执行。需要 Docker、可运行 armhf 的 binfmt/QEMU 或原生编译机，以及 [主说明](../../README.md)列出的打包依赖。旧 Docker builder 需要重新生成一次以安装 `squashfs-tools`。

~~~sh
docker build --network host --build-arg APT_PROXY -t rk3288-debian-builder:trixie .
make test
make kodi-zh-rootfs KODI_PROFILE=desktop
make kodi-zh-image KODI_PROFILE=desktop
make kodi-zh-rootfs KODI_PROFILE=native
make kodi-zh-image KODI_PROFILE=native
~~~

所需输入均位于被 Git 忽略的目录。可通过 Make 变量指定其他路径。

| 输入 | 来源 |
| --- | --- |
| `KODI_BASE` 和同路径的 `.json` | [媒体构建流程](../README.md)生成的 `rootfs-media-main10.tar`，或 [直启构建流程](../native-kodi/README.md)生成的 `rootfs-native-kodi.tar`。转换器核对输入的 SHA-256，沿用其维护账号配置。 |
| `KODI_DTB` 和同目录的 `VALIDATION.json` | 下文用 Linux v7.3.4 源生成的媒体 DTB。 |
| `KODI_BOOTLOADER` | `scripts/prepare-bootloader.py --from-rescue /path/to/sd-rescue` 生成的引导材料目录，或此前已准备好的同一目录。目录需包含 `components.json` 和它列出的公开引导组件。 |
| U-Boot `mkimage` | 主机 `u-boot-tools` 软件包。原工作区也可以使用 `sd-rescue` 已构建的主机工具。 |

~~~sh
python3 scripts/prepare-sources.py --tag v7.3.4 --output cache/linux-dt-v7.3.4
scripts/build-dtb.sh cache/linux-dt-v7.3.4 build/hevc-kodi/dtb
python3 scripts/prepare-bootloader.py --from-rescue /path/to/sd-rescue
~~~

原镜像使用 Linux `7.3.4+deb13-armmp`。重建基础媒体 rootfs 需要 [媒体构建说明](../README.md)中的同 ABI 内核包、WM8960 和 Hantro 模块及 Main10 组件。要包含 H.264 花屏和音频回环修复，请先重新生成基础 rootfs，再构建中文镜像。构建时下载的插件 ZIP 按清单校验 SHA-256，可缓存在 `cache/kodi-addons/`。Debian 包通过 APT 签名索引校验，可使用原有的 `scripts/apt-relay.py`。输出 `.img`、`.img.zst`、哈希及校验清单位于 `output/`。现有输出路径需要用新名称构建下一版。

更新插件时核对官方索引、目标 Kodi 版本、架构、依赖和实际加载结果，再更新锁清单对应条目。保持固定版本和 SHA-256。直启版通过只读 overlay 叠加中文字体和插件，底层 `SYSTEM` 保持可独立校验。为每个版本检验新 profile 首次启动语言和插件启用状态，再对板上 HDMI、手柄和本地游戏做实机测试。

# Debian armhf / LXDE SD 桌面镜像

本版本在已验证的 HDMI、SD、千兆网口、USB Host 和 WM8960 支持上增加 LXDE。使用原生 Debian 13 trixie armhf、`6.12.122+deb13-armmp`；桌面是 LightDM + LXDE/Openbox，包含面板、PCManFM 文件管理器、LXTerminal、Mousepad、显示设置和任务管理器，提供中文 locale 与 Noto 中文字体。

实验台默认自动进入普通用户 `desktop` 的 LXDE 会话，该用户没有 sudo 规则，口令锁定。UART 的 root 自动登录沿用显式 `--lab-serial-autologin` 构建选项；SSH 不开放口令或 root 登录。维护用户仍是独立的 admin，未将原系统 SSH 主机密钥复制到新镜像。

## 硬件基线

- `board/rk3288-7288mb-lxde.dts` 继承 `rk3288-7288mb-audio.dts`，保留已验证的 HDMI DDC/VOP、OTG Host VBUS 和 WM8960。
- eMMC、SDIO 和 GPU 继续禁用。Xorg 使用 modesetting + `AccelMethod=none`，本版本的桌面验证不代表 Panfrost/GPU 加速通过。
- WM8960 模块、48 kHz HP/MIC 默认路由和开机 mixer 服务包含在 desktop rootfs 中；模拟音频回环仍单独验收。
- 根分区是可写 ext4；未实现生产用只读根、A/B 更新或断电自动回退。

## 构建

在工程根目录执行，输出文件不可覆盖已有版本：

```bash
scripts/build-dtb.sh
python3 scripts/apt-relay.py --mirror https://mirrors.ustc.edu.cn -- \
  scripts/build-rootfs.sh --docker --profile desktop \
  --output build/rootfs-desktop-new.tar --lab-serial-autologin
pack-sd.sh --rootfs build/rootfs-desktop-new.tar \
  --dtb build/dtb/rk3288-7288mb-lxde.dtb \
  --output output/rk3288-debian-trixie-armhf-lxde-new.img
```

`desktop` rootfs profile 使用正常签名 APT 获取包，包含匹配内核的 WM8960 模块与服务。镜像使用 `lxde` DTB；原 `desktop.dts` 是独立的 Panfrost 候选，不用于本次软件渲染桌面。

## 交付物与校验

新版为 [lxde-usbfix.img](../output/rk3288-debian-trixie-armhf-lxde-usbfix.img)（4 GiB）和 [lxde-usbfix.img.zst](../output/rk3288-debian-trixie-armhf-lxde-usbfix.img.zst)。清单为同名 `.img.json`，电脑校验为 `.img.json.validation.json`，完整压缩解码校验为 `lxde-usbfix-compression.json`。

rootfs 静态检查见 `build/DESKTOP-ROOTFS-VALIDATION.json`，包括 LXDE session/程序、LightDM 与 graphical.target、普通桌面账号、中文 locale、WM8960 模块，以及空 machine-id/无 SSH 主机密钥。镜像的整盘 SHA-256、FAT/ext4、启动区和全部载荷均经独立校验。实际上板结果以 `hardware-tests/DESKTOP-LATEST` 指向的 `RESULTS.json` 为准，不将电脑检查等同于硬件启动成功。

## 通过串口与网口升级板上的 SD

流程见 [RAM SD 更新说明](../ram-updater/README.md)。写卡在 RAM initramfs 中完成，不覆盖仍挂载运行的 SD 根文件系统。SD 原状态先备份到电脑；原 eMMC 保持禁用。新镜像写完后完整直接回读 4 GiB，与镜像哈希一致才重启。

也可以使用 `write-sd.sh` 从电脑写卡，继续沿用设备身份、diskseq、`--execute` 与完整回读保护，详见 [主说明](../README.md)。

## 验收入口

UART 登录后检查 `systemctl status lightdm rk3288-wm8960`、`loginctl list-sessions`、`pgrep -a -u desktop` 和 `/proc/asound/cards`。在 desktop 的 X 会话运行 `xdpyinfo` / `xrandr --current`，再检查面板、文件管理器、终端、编辑器和截图。图形会话截图能证明服务端渲染结果，HDMI 实物目视、键鼠手感与长期稳定性仍应单独观察。

参考：[Debian LXDE core 包](https://packages.debian.org/trixie/lxde-core)、本工程 `config/packages-desktop.txt` 与 `desktop/rootfs-overlay/`。


内核升级应重新生成并校验对应整卡启动材料；此板的原 U-Boot 从 raw parameter/resource/boot 区读取，不能假定在根分区内安装新 kernel 包就已更新实际启动内核。自编 WM8960 模块也必须与实际启动内核匹配。

## 2026-12-20 LXDE 实机 USB 热插拔修正

先在 PARTUUID 为 `22eaa9e8-02` 的 SD 卡上更新 raw resource、FAT board.dtb 和 udev 规则。新版镜像复用原 desktop rootfs 的软件包，加入同一条 udev 规则后重新打包。从镜像读回的 raw resource、FAT board.dtb 和 udev 规则均与板端部署包逐字节一致。用户确认 HDMI 上的鼠标指针可移动。新版整卡镜像已完成电脑端校验，尚未整卡重刷启动。

- `90-rk3288-usb-hubs.rules` 让 ff540000、ff580000 下的 USB Hub 保持唤醒，避免空闲后漏检。其他类型的 USB 设备保留原电源策略。代价是空闲功耗可能增加。
- LXDE 设备树禁用自检超时的 ff8a0000 加速器，使用内核软件实现。日志中的 Rockchip (Device Tree) 是调用栈的平台信息。DWC2 的 vusb_a/vusb_d 仍使用 dummy regulator，未推测板上供电连接。
- 修正前已经观测到鼠标事件和光标移动。重启后靠 HDMI 上层的 1ea7:0064 自动枚举。通过 sysfs 停用对应 Hub 端口 6 秒再启用，设备号从 4 变为 5，Xorg 再次注册鼠标。其余三口本轮未逐一插拔。串口日志在 `build/usb-repair/{boot,recheck}.log`。
- 板端备份位于 `/root/before-usbfix/`。原 resource.img 对应 SD 偏移 16 MiB 起的 16 MiB，原 board.dtb 对应 FAT 根目录。仅恢复 FAT 文件不会回退当前启动路径。udev 规则单独位于 `/etc/udev/rules.d/90-rk3288-usb-hubs.rules`。

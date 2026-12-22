# J505 / F26 原固件音频拓扑核对

结论：原固件没有把 J505 描述为 RK3288 内置模拟 Codec。SoC 侧是 I²S 数字控制器，板上模拟音频由外置 Codec 处理；J505 的实际模拟走线在 DTS 中没有描述，不能仅据 DTS 确认其归属 WM8960。

材料为从原 resource 提取的 `sd-rescue/assets/board-original.dtb`，本次再次核对与备份 resource 的 rk-kernel.dtb 条目逐字节一致；不是现代 Debian 或救援版修改后的 DTB。DTB 为 102850 字节，SHA-256 `2adc5e094a209f8e7e0ea3a11d2134eb5f52c5896e4552b4f1abe5899f4232c5`。对应反编译源 `board-original.dts` 的哈希和字段核对见 `J505-TOPOLOGY.json`，带原行号节选见 `J505-TOPOLOGY.txt`，主报告证据 76。

| 原 DTS 位置 | 声明内容 | 能说明什么 |
|---|---|---|
| L4808 | i2c@ff660000/wm8960@1a，phandle 0x120 | 外置 WM8960，控制地址 0x1a |
| L4811–4812、L133–143 | hp-det-gpio=<0xbc 9 1>、mp-det-gpio=<0xbc 7 0>；0xbc 为 gpio7 | DTS 将 GPIO7_B1 声明为耳机检测、GPIO7_A7 声明为麦克风检测；极性标志分别低/高有效，实际板上电气行为尚未复测 |
| L4873 | i2c@ff160000/rk1000_codec@60，phandle 0x11f | 另外声明的外置 RK1000 Codec，不能把 rockchip 前缀理解为 RK3288 片内 Codec |
| L5047–5060 | rockchip-i2s@0xff890000，phandle 0x11c | SoC 数字 I²S 控制器 |
| L5795–5818 | 两个声卡节点分别将 0x11f/0x120 接到 0x11c | RK1000 与 WM8960 都声明连接同一个 I²S 控制器 |
| 整份 DTS 精确名字检查 | 没有 J505、F_AUDIO、LIN_L/R、HP_L/R、MIC_DET、HP_DET | 不存在从排针丝印网络到具体 Codec 模拟引脚的可查映射 |

原系统上电日志另有 WM8960 注册、Headphone Jack 与 I²S mapping ok；RK1000 则有 I²C -11 报错。驱动绑定或声卡注册本身不能证明芯片实装/通信成功。WM8960 因而是更有软件证据的候选，但这仍不是 J505 到 WM8960 的 PCB 连线证明。

Rockchip RK3288 Datasheet Rev 2.4 §1.2.17 描述的是 I²S/PCM 与 SPDIF 数字音频接口，可与本板的外置 Codec 拓扑相互印证：[数据手册第 18 页](https://rockchip.fr/RK3288%20datasheet%20V2.4.pdf#page=18)。

进一步确认 J505 应核对板上走线/原理图，或断电后沿对应电阻、电容网络做连通映射；HP_DET/MIC_DET 与 GPIO7_B1/GPIO7_A7 的对应可作为验证线索。模拟音频路径可能经过电容、串阻和其他电路，不应仅凭一次蜂鸣判断整条音频路径。

此轮优先完成原 DTS 检查，没有加载新的音频设备树或 WM8960 模块。前一步通过签名 APT 启动的 alsa-utils、gcc、make 和匹配 6.12.122 头文件的安装已完成；现有板端仍是 HDMI 测试 DT、没有 ALSA 声卡，状态记录位于 hardware-tests/AUDIO-LATEST 指向的目录。

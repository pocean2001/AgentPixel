# 协议速查（来自 CH582_RGB2812 固件）

配套固件：CH582_RGB2812（CH582F，WS2812）。设备 VID:PID = `0C21:0130`，
USB 复合设备：MI_00 = HID（iface0，usage page 0xFF00），MI_01 = CDC-ACM（串口）。

## 1. HID — VibeKey 64B 帧

每帧 64 字节：

```
[0]   = 0x55        报告 ID（报告描述符 Report ID=0x55, Count=63）
[1]   = cmd         命令
[2..] = payload
[63]  = XOR([1..62])
```

常用命令：

| cmd | 名称 | payload | 说明 |
|---|---|---|---|
| 0x0B | INFO | — | 读状态（VibeKey 标准布局，无 MODE/BRIGHT） |
| 0x0E | SET_LED | mode,param,bright,r,g,b | 设置灯效，回 ACK |
| 0x0D | SAVE | — | 回 saved（灯效不写 flash） |
| 0x10 | CONFIG_STRIP | nLo,nHi,bright | 设颗数（1..256） |
| 0x11 | SET_PIXEL | idxLo,idxHi,r,g,b | 设单颗 |
| 0x12 | PATTERN_LOAD | frame,half,data[30] | 写自定义帧，分两包（half 0/1，各 32B） |
| 0x13 | PATTERN_CFG | slot,frames,interval,flags,r,g,b | 配置并进入 PATTERN 播放 |
| 0x14 | STREAM | flags,data[60] | 实时帧流：逐包组帧，帧齐自动 flush（固件 ≥ 2.1-STREAM） |

`0x14 STREAM` 详解：`[2]=flags`（bit0=编码 0 调色板索引 1B/像素 / 1 RGB24 3B/像素；bit1=帧齐回 ACK；bit2=帧复位，建议每帧首包置位）；`[3..62]=60B 数据`。帧满设备颗数即自动 flush 并复位索引，可连续无限流。调色板与 PATTERN 共用（1=主色，12–15=主色 25/50/75/100% 亮度阶），亮度沿用 gEffect.brightness。实测：64 颗调色板帧 2 包，固件侧上限 ~500fps（SPI 刷写 1.9ms）；256 颗硬顶 135.6fps（刷写 7.4ms，实测吻合）。CDC 通道不支持（AT 行组帧与二进制流冲突）。

应答：`0x06` ACK / `0x07` NAK，`[2]=status`（0=OK），`[3..5]=回显`，`[8]=XOR([1..8])`。

SET_LED 的 ACK 回显 `[3]=mode [4]=param [5]=bright`（压测据此校验）。

## 2. HID INFO 帧布局

```
[0]=0x55 [1]=0x0B
[4]=12 [5]=8(max槽) [6]=1(编码器) [7]=0(DIP) [8]=2(层) [9]=1(产品版本)
[10..12]="VK1" [13]=0x6F(caps, bit6=RGB) [14]=4(revision)
[17..18]=像素数(LE) [19]=通道数(1)
```

**注意**：HID INFO 不含 MODE/PARAM/BRIGHT。要读完整当前状态用 CDC `AT+INFO`。
（这也是 `led_control.py info` 默认先开 CDC 读的原因。）

## 3. CDC — AT 指令

串口 115200-8-N-1，每条命令 `\r\n` 结尾。固件回 `OK` / `ERR:PARAM` / 数据行。

| 命令 | 说明 |
|---|---|
| `AT` | 链路检查 → `OK` |
| `AT+HELP` | 帮助 |
| `AT+INFO` | `INFO: FW=1.1 PIXELS=64 MODE=9 PARAM=0 BRIGHT=96 CH=1` |
| `AT+OFF` | 熄灯 |
| `AT+LED=<m>,<p>,<b>,<r>,<g>,<bl>` | 设置灯效 |
| `AT+STRIP=<pixels>,<bright>` | 设颗数/默认亮度 |
| `AT+PATTERN=<slot>,<frames>,<int10ms>,<flags>,<r>,<g>,<b>` | 配置 PATTERN 播放 |

`AT+LED` 参数校验：`m ≤ RGB_MODE_MAX`，`bright/r/g/b ≤ 255`，SINGLE 时 `param < pixels`，
PATTERN 时 `param 低4位 ≤ 8`（内置形状槽位）。

**CDC 不提供写自定义帧的命令**——写帧必须走 HID `0x12`。这是 `char/draw/load/scroll` 只能用 HID 的原因。

## 4. 模式与图案编号

模式（mode，`config.h`）：

```
0 OFF   1 SINGLE   2 CHASE   3 BREATH   4 AUTO
5 PIXELS 6 RAINBOW 7 COLOR_WIPE 8 SCAN  9 PATTERN
```

PATTERN 的 param：
- `0` = 自定义帧（帧内容由 `0x12` 写入，播放参数由 `0x13` 配置）
- `1..8` = 内置形状：1 HEART 2 ARROW 3 STAR 4 RING 5 DIAMOND 6 SMILE 7 WAVE 8 CHECKER
- bit7 = 倒放标志

## 5. 播放参数（PATTERN_CFG / AT+PATTERN）

| 字段 | 范围 | 说明 |
|---|---|---|
| slot | 0–8 | 0=自定义帧，1–8=内置 |
| frames | 1–8 | 自定义帧数（上限 8） |
| interval | 1–255 | 帧间隔 ×10ms（10–2550ms） |
| flags | bit0 | 1=倒放 |
| r,g,b | 0–255 | 主色覆盖；三个全 0 则沿用 gEffect 主色 |

## 6. 硬件

- MCU：CH582F（QFN28），SPI0-DMA 驱动 WS2812，PA14/MOSI（pin26）接 DIN。
- 编码：GRB，3bit@2.5MHz（0=100b，1=110b），复位 70.4us。
- 默认 64 颗（8×8）；颗数 1..256 可配。上电 19 步自检约 7 秒。
- 电平：GPIO 3.3V；5V 供电灯板需电平转换 + 共地。

## 7. 4PWM RGBW 板（`rgbw_4pwm`，另一套固件）

4PWM 固件工程：CH582_AgentPixel_4PWM，同样 VID:PID=`0C21:0130`
（复合设备 HID+CDC 沿用），但**没有** WS2812 / 8×8 帧缓冲。

硬件：PWMX4=PA12(pin28)→R，PWMX5=PA13(pin27)→G，PWMX7=PB4(pin15)→B，
PWMX9=PB7(pin14)→W；Fout=60MHz/60/256=3906Hz，8bit，低有效（共阳灯）。
避开 USB(PB10/11)、UART1 调试(PA9/PA8)、TIO(PB14)、RST(PB23)。

### HID 扩展命令

| cmd | 名称 | payload |
|---|---|---|
| 0x15 | SET_RGBW | `[2]R [3]G [4]B [5]W [6]bright` |
| 0x16 | SET_CHANNEL | `[2]ch(0..3) [3]level [4]bright` |
| 0x10 | CONFIG_STRIP | `[2]=4(低) [3]=0(高) [4]=bright`（兼容 CLI strip） |

0x0E SET_LED payload 末字节 `[8]` 扩展为 W（原板忽略）；0x0E 仍兼容 6 参数老帧。
INFO 帧 `[17..18]=4`（通道数）、`[19]=4`。

### CDC 扩展命令

```
AT+INFO    -> INFO: FW=1.0-4PWM PIXELS=4 MODE=.. BRIGHT=.. CH=4 DUTY=r,g,b,w
AT+RGBW=r,g,b,w[,bright]
AT+CH=ch,level[,bright]      ch:0=R 1=G 2=B 3=W
AT+LED=m,p,b,r,g,b[,w]
AT+STRIP=4,bright            通道数固定 4
AT+OFF
```

模式：0 OFF 1 SINGLE 2 CHASE 3 BREATH 4 AUTO 6 RAINBOW 7 COLOR_WIPE
8 SCAN 12 RGBW(4 路直驱)。无 PATTERN/PIXELS/逐像素命令。

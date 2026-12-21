---
name: agent-pixel
display_name: AgentPixel 灯板控制
display_name_en: AgentPixel LED Matrix Control
description: '控制 AgentPixel LED 灯板，支持 square_8_8(8x8/64颗)、singlerow_18(单列18颗)、rgbw_4pwm / double_rgb(四色 RGBW) 板级——自动适配颗数与可用能力——设置基础模式(跑马/呼吸/彩虹/扫描等)、显示内置图案、写字母数字(8x8点阵)、画自定义图形、上下/左右翻滚动画(速度颜色可配或随机)、创作帧序列、实时整帧刷新高帧率自绘动画、状态形状图标UI(箭头=运行/双杠=暂停/方框=停止等, 自动适配板型)；并能把 WorkBuddy/Codex 会话状态(running/busy/waiting/idle/offline)映射成灯效(如 run 幻彩跑马灯、idle 绿色呼吸灯)，映射可用命令配置。当用户说"灯板显示XX""让LED显示笑脸/字母A/星星""跑马灯/呼吸灯/彩虹""上下滚动/左右翻滚""随机灯效""换个颜色亮度""熄灯""查灯板状态""按工作状态变色/状态灯/干活时跑马灯空闲时呼吸/配置状态灯"时使用。触发词: 灯板、LED、RGB、点阵、单列灯带、18颗灯、四色灯板、double_rgb、rgbw_4pwm、square_8_8、singlerow_18、板级定义、跑马灯、呼吸灯、彩虹、翻滚、滚动、画图形、写字母、状态灯、状态图标、状态联动、箭头、暂停、停止、AgentPixel。'
description_zh: '控制 AgentPixel RGB 灯板，支持 square_8_8(8x8/64颗)、singlerow_18(单列18颗)、rgbw_4pwm / double_rgb(四色 RGBW) 板级。覆盖基础模式、内置图案、8x8 字母数字与自定义点阵、上下左右翻滚动画、随机生成灯效与帧序列创作、实时整帧刷新高帧率动画、状态形状图标UI(自动适配板型)；支持 WorkBuddy/Codex 会话状态映射为灯效(状态灯)，映射可用命令配置。灯板 USB 插入即可使用，状态灯需先 install 注册。原生状态灯程序零额外依赖、冷启动快、无弹窗，install 自动探测；无原生程序时自动回退 Python。'
description_en: 'Control AgentPixel LED boards with square_8_8 (8x8/64 LEDs), singlerow_18 (single row of 18), and rgbw_4pwm / double_rgb (four-channel RGBW) board profiles: base modes, built-in shapes, 8x8 letters/digits and custom bitmaps, up/down/left/right scrolling, frame-sequence authoring, real-time full-frame animations, status shape-icon UI with automatic board detection, and configurable WorkBuddy/Codex session-state-to-effect mapping (status light, enabled via hook install). Plug in the board to use it; run install once to enable the status light.'
examples_zh:
- '灯板显示个笑脸'
- '显示字母A，蓝色，亮度20%'
- '让STAR向上翻滚，速度100毫秒，青色'
examples_en:
- 'Show a smiley face on the LED board'
- 'Display letter A in blue at 20% brightness'
- 'Scroll STAR upward at 100ms per frame in cyan'
version: 1.4.0
author: "AgentPixel"
agent_created: true
compatibility: 'Windows 10/11 x64; 需 AgentPixel 灯板 USB 插入; Python 3 或随包提供的原生状态灯程序'
---

# AgentPixel 灯板控制

控制 AgentPixel LED 灯板。所有操作通过 `scripts/led_control.py` 完成，连接自动选择可用通道，无需手工指定。

## 环境检查（首次必做）

```bash
pip install hidapi pyserial
python scripts/led_control.py info
```

- `info` 能返回板子信息 → 灯板在线。
- 报「未找到设备」→ 确认 USB 插入、设备管理器中出现 AgentPixel 设备，或换一根数据线。

脚本路径（下文命令均以此为准）：`scripts/led_control.py`，可加 `--bright` 等通用选项。

## 板级定义（选板）

不同物理灯板颗数/布局不同。选板后命令**自动带入颗数与跑马路径**，并屏蔽该板不适用的模式：

```bash
python scripts/led_control.py boards                                   # 列出全部板级
python scripts/led_control.py mode BREATH GREEN 72 5 --board singlerow_18
```

| 板级 | 物理形态 | 颗数 | 跑马路径 | 禁用项 |
|---|---|---|---|---|
| `square_8_8` | 8×8 阵列灯（默认） | 64 | 单颗沿四边绕圈（28 格） | 无 |
| `singlerow_18` | 单列 18 颗灯 | 18 | 沿灯带线形跑 | `shape/char/draw/load/frame/scroll`、`mode PATTERN` |
| `rgbw_4pwm` | 四色 RGBW 灯板 | 4 通道 | 线形 | `shape/char/draw/load/frame/scroll/stream/stream_scroll/rainbow`、`mode PATTERN/PIXELS/COLOR_WIPE/SCAN` |
| `double_rgb` | 当前四色灯板的正式板级名（硬件同 rgbw_4pwm） | 4 通道 | 线形 | 同 `rgbw_4pwm`；`rgbw/channel/fx` 均可用 |

- 兼容别名：`squre_8_8`、`8x8` → `square_8_8`；`line18`、`single18` → `singlerow_18`；`4pwm`、`rgbw`、`rgbw4` → `rgbw_4pwm`；`doublergb`、`drgb` → `double_rgb`。
- `--board` 自动设颗数；显式 `--pixels` 可覆盖颗数，但**跑马路径仍按板级走**——单列板不会绕四边。
- 状态灯同理：`status_map.json` 设 `"board": "singlerow_18"` 即每个 hook 自动带 `--board`；`"pixels": null` = 跟随板级，填数字才覆盖。

## 能力速查

| 需求 | 命令 |
|---|---|
| 列板级定义 | `boards` |
| 四色灯板整体设色（仅 rgbw_4pwm） | `rgbw <R>,<G>,<B>,<W> [亮度]` |
| 设单路 R/G/B/W（仅 rgbw_4pwm） | `channel <R\|G\|B\|W\|0..3> <级别> [亮度]` |
| 灯效动画（仅 rgbw_4pwm） | `fx <模式> [speed] [hue] [bright] [颜色] [颜色2]` |
| 读状态 | `info` |
| 基础模式（10 种） | `mode <模式> [颜色] [亮度]` |
| 七彩跑马（路径随板级） | `rainbow [--speed 毫秒]` |
| 幻彩呼吸（变色+呼吸） | `rainbow_breath [--duration 秒] [--period 毫秒]` |
| 内置图案（8 种，仅 square_8_8） | `shape <形状> [颜色] [亮度]` |
| 写字母/数字 | `char <字符> [颜色] [亮度]` |
| 画自定义点阵 | `draw <点阵文件> [亮度]` |
| 上下/左右翻滚 | `scroll <方向> <源> [速度ms] [颜色]` |
| 实时整帧刷新动画（高帧率） | `stream <slide\|comet\|breath> [fps] [颜色] [亮度]` |
| 整帧流滚动（滑入滑出） | `stream_scroll <源> [fps] [颜色] [left\|right]` |
| 状态形状图标（带板型识别） | `status_icon_show.py show <状态>` / `cycle`（见状态图标章节） |
| 写帧到槽位（创作） | `load <点阵文件> <槽位>` + `frame <槽位> [亮度] [颜色]` |
| 熄灯 | `off` |

## 四色 RGBW 灯板（`rgbw_4pwm` / `double_rgb`）

- **亮度语义**：数值 0 = 灭，255 = 最亮。`rgbw 0,0,0,0` 或 `off` 是灭灯，`rgbw 255,255,255,255` 是全亮。
- **颜色映射**：用户板实际接线绿蓝两路对调，板级自动处理，命令里的"绿/蓝"按**颜色语义**写即可，无需关心通道顺序。该映射只影响本板级。

```bash
python scripts/led_control.py rgbw 255,64,0,32 200 --board double_rgb
python scripts/led_control.py channel W 128 200 --board double_rgb
python scripts/led_control.py mode BREATH 0x0080FF 120 1 --board double_rgb
python scripts/led_control.py mode RAINBOW --board double_rgb      # RGB 循环
python scripts/led_control.py off --board double_rgb
```

- `rgbw`：一次设 4 路级别 0..255；`channel`：单独设一路（亮度可省，默认 255）。
- 与 8×8 点阵相关的命令/模式全部禁用（见板级表）；基础模式仍可用
  `OFF/SINGLE/CHASE/BREATH/AUTO/RAINBOW`。
- 状态灯全局 `board` 设为 `double_rgb`（或 `rgbw_4pwm`）即可自动带该板级；
  映射值用 `rgbw ...` / `channel ...` / `fx ...` 这类线性灯效，别配图案类命令。
  当前板级默认映射就是「运行红灯快闪 / 休闲绿灯呼吸」，见状态灯章节。

### 灯效动画 `fx`

一次下发后**板子自己持续播放，无需上位机反复下发**。
`fx <模式> [speed] [hue] [bright] [颜色] [颜色2]`；颜色=名字(RED/GREEN/...)或 `R,G,B[,W]`，
颜色2 仅 CROSSFADE 用。speed 数值越大周期越长（150≈3 秒，5≈100 毫秒，0=静态），hue=换色速度（0=不换色）。

| 模式 | 说明 | 关键参数 |
|---|---|---|
| `STATIC` | 单色常亮，按 RGB 配比+亮度 | 颜色、bright |
| `BLINK` | 单色闪动，亮灭各半周期 | speed、颜色 |
| `BREATH` | 单色呼吸（连续平滑） | speed、颜色 |
| `HUEBREATH` | 变色呼吸：色相流动+亮度呼吸 | speed（呼吸）、hue（变色）、bright |
| `STROBE` | 爆闪，短促强闪 | speed、颜色 |
| `HEARTBEAT` | 心跳双脉冲"咚-咚---" | speed、颜色 |
| `CROSSFADE` | 双色渐变（色A↔色B） | speed、颜色、颜色2 |
| `HUECYCLE` | 彩虹流：色相循环，speed=0 常亮 | hue、speed |

```bash
python scripts/led_control.py fx BREATH 150 0 200 RED --board double_rgb      # 红呼吸3秒
python scripts/led_control.py fx HUEBREATH 150 40 255 --board double_rgb      # 变色呼吸
python scripts/led_control.py fx CROSSFADE 150 0 200 RED BLUE --board double_rgb
python scripts/led_control.py fx HEARTBEAT 150 0 255 RED --board double_rgb   # 心跳3秒
python scripts/led_control.py fx HUECYCLE 0 60 255 --board double_rgb         # 彩虹常亮流转
```

## 基础模式

`mode <模式> [颜色] [亮度]`；模式名：

```
OFF SINGLE CHASE BREATH AUTO PIXELS RAINBOW COLOR_WIPE SCAN PATTERN
```

- `CHASE` 跑马、`BREATH` 呼吸、`COLOR_WIPE` 色块推进、`SCAN` 往返扫描最常用。
- 颜色可填名称或 `0xRRGGBB` 或 `R,G,B`；亮度 0–255（**20% ≈ 51**，50% ≈ 128）。
- 例：`mode CHASE GREEN 128`、`mode BREATH 0x8000FF 60`。

## 七彩跑马（单颗跑，路径随板级）

`rainbow`：**单颗灯沿 8×8 四边顺时针绕圈，颜色随时间循环变化（七彩）**，每次先清屏再亮一颗，无残影；
颗数 ≠64 时退化为沿整条灯带线形跑马。

```bash
python scripts/led_control.py rainbow                     # 默认 8 秒
python scripts/led_control.py rainbow --duration 0        # 无限循环（状态灯用）
python scripts/led_control.py rainbow --speed 50 --period 4000 --bright 160
```

- `--speed <毫秒>`：每步间隔（默认 80，越小越快）。
- `--period <毫秒>`：颜色转一圈周期（默认 2600）。
- `--duration <秒>`：运行时长（默认 8），`0` = 无限循环；Ctrl+C 可提前停。
- 停止后最后一颗灯保持点亮，用 `off` 熄灯。

## 幻彩呼吸（变色 + 呼吸）

`BREATH` 只呼吸单色，`RAINBOW` 只轮转颜色不呼吸。`rainbow_breath` 把两者合成：
**颜色渐变 + 明暗呼吸**的幻彩效果。

```bash
python scripts/led_control.py rainbow_breath                      # 默认 8 秒
python scripts/led_control.py rainbow_breath --duration 30        # 跑 30 秒
python scripts/led_control.py rainbow_breath --duration 20 --period 4000 --bright 180
```

- `--duration <秒>`：运行时长（默认 8），脚本期间持续改色；Ctrl+C 可提前停。
- `--period <毫秒>`：颜色转一圈的周期（默认 2600）。
- `--grade <0-5>`：呼吸档位，数字越大越慢（默认 1；要慢用 4/5）。
- `--fade <毫秒>`：启动亮度淡入时长（默认 600，0=不淡入），状态切换进场柔和。
- `--bright <0-255>`：呼吸亮度上限（默认 200）。
- 停止后板子保持呼吸最后一种颜色，用 `off` 熄灯。
- 也可作为状态灯映射值：`status_light.py set idle rainbow_breath` 需注意它是阻塞命令，仅在按键/单次触发场景用。

## 内置图案

`shape <形状> [颜色] [亮度]`，形状：

```
HEART ARROW STAR RING DIAMOND SMILE WAVE CHECKER
```

例：`shape SMILE YELLOW`、`shape STAR CYAN 150`。

## 写字母 / 画图形（仅 square_8_8）

`char <字符> [颜色] [亮度]`：内置 5×7 字库，支持 `A-Z` `0-9`，自动居中映射到 8×8 点阵。
例：`char A WHITE 200`、`char 8 RED`。

自定义图形用 `draw <点阵文件> [亮度]`：点阵文件是 **8 行 × 8 字符** 的纯文本，`.` = 灭，其他字符 = 亮。例：

```
..####..
.######.
##.##.##
########
########
.######.
..#..#..
.#....#.
```

点阵文件、调色板索引（高级：每格可用 0–15 索引控制多色）、字库全表见 `@references/patterns.md`。

## 翻滚动画（上下 / 左右，仅 square_8_8）

`scroll <方向> <源> [速度ms] [颜色]`，下发一次即持续播放，**不占后续连接带宽**。

- 方向：`up` `down` `left` `right`
- 源：内置图案名（HEART/STAR/...）、单个字母数字、或 `RANDOM`（随机点阵）
- 速度：帧间隔毫秒，**越小越快**（40=快，120=默认，300=慢，上限 2550ms）
- 颜色：任意颜色名，或 `RANDOM`（随机取色）
- 亮度：用通用选项 `--bright <0-255>` 指定

例：

```bash
python scripts/led_control.py scroll up STAR 100 CYAN
python scripts/led_control.py scroll left A 80 RANDOM --bright 180
python scripts/led_control.py scroll right RANDOM 60 RANDOM
python scripts/led_control.py scroll down HEART 150 MAGENTA
```

## 整帧刷新模式（stream，高帧率自绘动画）

### 是什么

基础模式与图案循环都由板子自己算、自己播；**整帧刷新模式**反过来：上位机算好每一帧的完整画面，
逐帧推给灯板，板子收到一帧刷一帧。亮度曲线、渐变、动画逻辑全在上位机，改效果无需更换板子设置。

对比：`scroll` = 下发一次自主循环（不占后续带宽）；`stream*` = 每帧都传输，换来获取实时可控的位置/速度/颜色/曲线。

### 命令

`stream <效果> [fps] [颜色] [亮度]`。

- 效果：`slide`（亮度波滑动）/ `comet`（彗星亮头+尾迹）/ `breath`（全局呼吸，感知曲线 x^2.2）
- fps 默认 30；`--duration 秒` 控制时长（默认 8，0=无限）
- 调色板编码（slide/comet）用 12–15 级主色亮度阶；breath 走精确颜色，颜色随帧可控

例：

```bash
python scripts/led_control.py stream comet 60
python scripts/led_control.py stream slide 30 BLUE 96
python scripts/led_control.py stream breath 40 RED --duration 4
```

`stream_scroll <源> [fps] [颜色] [left|right]` 是整帧流版的滑入/滑出滚动（区别于 `scroll` 的 8 帧环绕）：
每帧上位机生成，源从屏外滑入到另一侧滑出。默认 12fps/蓝色/向右（`right`=从左到右）。例：

```bash
python scripts/led_control.py stream_scroll A 12 BLUE right --duration 6
python scripts/led_control.py stream_scroll STAR 20 RED left
```

### 帧率能力（实测，全帧确认）

| 板子 | 实测 | 瓶颈 |
|---|---|---|
| 64 颗 @60fps | 60.0fps，全帧确认 | — |
| 64 颗 火力全开 | 170~246fps | 上位机性能 |
| 256 颗 全速 | **135.6fps 钳死** | 板子刷写上限 |

人眼 >60fps 无意义，常规用 30~60fps；高帧率主要给细腻渐变/视频用。256 颗时刷写是硬顶，跟通道无关。

### 自定义动画

调 `scripts/led_control.py` 的 `Channel.stream_frame(...)` 可逐帧自组画面，颜色、曲线、渐变全部上位机计算，
改曲线立即生效。

## 状态图标 UI（形状指示状态，仅 square_8_8）

在灯色之外用**形状图标**指示状态：箭头=运行、双杠=暂停、方框=停止等，远比纯色直观。
由 `scripts/status_icon_show.py` + `scripts/status_icon8.py` 实现，走整帧刷新。

**内置 10 图标**：RUN▶运行 / PAUSE‖暂停 / STOP■停止 / BUSY⧗忙 / WAIT?等待 / ERROR✕错误 / WARN⚠警告 / OK✔成功 / IDLE○空闲 / BOOT⚡启动。

**板型自动识别**：执行时自动识别当前连接的板子：

| 识别结果 | 处置 |
|---|---|
| 四色 RGBW 板 | 无点阵显示能力 → 提示降级纯色，跳过图标 |
| 点阵板 + 整帧刷新可用 | 自动选为目标，整帧流显示图标 |
| 点阵板 + 整帧刷新不可用 | 提示更换支持整帧刷新的板子 |
| 无法识别 | 标记 unknown，跳过 |

多板同插时自动挑出点阵板，无需 `--board`。

```bash
python scripts/status_icon_show.py list                # 列图标+映射(带 ASCII 预览)
python scripts/status_icon_show.py show error 8        # 显示错误图标 8 秒
python scripts/status_icon_show.py cycle 1.2 5         # 10 图标轮播, 1.2s/个, 5 轮
```

**配置**：`~/.workbuddy/agent-pixel/status_icons.json`，每个状态可改 `icon`/`color`/`bright`；`icon` 填 `null` 退化为纯色全屏（与 status_map 行为兼容）。颜色用名称（RED/GREEN/.../ORANGE）或 `R,G,B`。首次运行自动生成默认配置。

**收尾保证**：show/cycle 结束自动"空帧清屏 + 模式复位"两步——只清屏不复位模式的话，残留的图案任务会重画旧帧（实测踩过的坑）。

## 创作模式（帧序列，仅 square_8_8）

板子支持 8 个自定义帧槽位（0–7）。创作流程：

1. 准备 8×8 点阵文件（见 `@references/patterns.md`）；
2. `load <点阵文件> <槽位>` 写入；
3. `frame <槽位> [亮度] [颜色]` 显示该帧；
4. 多帧动画用 `scroll`（自动写 8 帧 + 配置播放），或手写脚本逐帧 `load` 后自行配置播放。

## 状态灯（WorkBuddy / Codex 会话状态联动）

让灯板随 Agent 状态自动变色。由 `scripts/status_light.py` 实现：hook 把事件翻译成状态，再查映射表设灯效。
**随包提供原生状态灯程序**（零额外依赖、冷启动快、无弹窗，`install` 自动探测；无原生程序时自动回退 Python）。

命令行直调 `led_control.py` 灯效命令（off/mode/fx/shape/draw/stream 等）会**自动暂停 hook 状态灯**
（`enabled=false`，所有状态让路），恢复跑 `status_light.py enable`。想在灯色基础上叠加**形状图标**
（箭头=运行/方框=停止等），见「状态图标 UI」章节（图标显示目前为手动命令，hook 联动可扩展）。

**首次启用（一次性）**：

```bash
python scripts/status_light.py install    # 注册 hook 到 WorkBuddy/Codex（幂等，自动备份）
```

注册后会话状态变化会自动触发：`SessionStart/UserPromptSubmit/PreToolUse/PostToolUse/Stop/SessionEnd` → `running/busy/idle/offline`。

**状态 → 灯效映射**（默认随板级切换，`set-board` 切换时自动重置）：

| 状态 | 8x8/单列板默认 | 四色灯板默认（`rgbw_4pwm`/`double_rgb`） | 含义 |
|---|---|---|---|
| `running` | `rainbow` | `fx BLINK 5 0 255 RED` | 会话启动：8x8=七彩跑马；四色板=**红色快闪**（100ms） |
| `busy` | `rainbow` | `fx BLINK 5 0 255 RED` | 干活中：同上 |
| `waiting` | `mode BREATH CYAN 40` | `fx BLINK 40 0 200 CYAN` | 等待：青色慢闪（800ms） |
| `idle` | `mode BREATH GREEN 72 5` | `fx BREATH 150 0 200 GREEN` | 空闲：8x8=绿慢呼吸；四色板=**绿色呼吸**（3s） |
| `offline` | `off` | `off` | 会话结束：熄灯 |

四色灯板用 `fx` 灯效——**一次下发，板子自己持续播放，无需反复下发**。当前配置：`board=double_rgb`。

**长时灯效**：`rainbow` / `rainbow_breath` 由后台进程持续刷帧（PID 记录在 `~/.workbuddy/agent-pixel/effect.pid`），启动时 600ms 亮度淡入，切换到其他状态时自动终止；同状态重复触发（如连续的 Stop 事件）只跳过不重启。模式/图案/翻滚等自主播放的效果是一次性命令，不占后台进程。

**配置命令**（用户说"把 idle 改成红色呼吸"直接用 `set`）：

```bash
python scripts/status_light.py show                        # 查看当前映射
python scripts/status_light.py set-board double_rgb         # 切板级并重置为该板默认映射
python scripts/status_light.py set idle mode BREATH RED 60  # 改 idle 为红色呼吸
python scripts/status_light.py set running scroll right STAR 100 RANDOM  # 换更炫的
python scripts/status_light.py set busy mode CHASE MAGENTA 160
python scripts/status_light.py apply idle                  # 手动触发测试
python scripts/status_light.py enable | disable            # 开 / 关状态灯
python scripts/status_light.py uninstall                   # 卸载 hook
```

映射存 `~/.workbuddy/agent-pixel/status_map.json`（用户态，升级 skill 不丢）。灯效值就是 `led_control.py` 的参数串。

**硬约束**：
- hook 回调**全程静默、退出码恒 0**，灯板没插也不卡住 Agent。
- 同状态 2 秒去重，防止高频工具调用把跑马灯反复重置（`status_map.json` 的 `dedupe_sec` 可调）。
- **idle 优先级最低**：手动运行 `led_control.py` 成功下发后的 `idle_hold_sec`（默认 600 秒）窗口内，hook 触发的 idle **不会覆盖**手动设置的灯效；busy/running/waiting 等更高优先级状态生效时自动解除保持；`status_light.py apply <state>` 显式测试不受窗口限制。
- 要真正自动联动必须先 `install`；`apply` 只是一次性手动触发。
- 程序直接退出（不在会话中）时状态灯不会自动熄灭——这是事件机制限制，非 bug。

## 通用选项

```
--board <name>       板级定义：square_8_8(默认) / singlerow_18 / rgbw_4pwm / double_rgb
--bright <0-255>     亮度
--pixels <n>         颗数，覆盖板级默认值（1..256）
```

演示完用 `off` 熄灯。

## 硬约束（别踩）

1. **板级决定可用能力**：`singlerow_18` 不支持图案/字模/翻滚/帧写入与 `PATTERN` 模式（依赖 8×8 帧缓冲），下发会直接报错；状态灯映射里配了这些命令在该板上同样失败。先 `boards` 看禁用项。
2. **亮度设置**：已在图案模式时，单纯改颗数不会改当前亮度；脚本已自动处理。
3. 帧数上限 **8**，速度上限 255（=2550ms）。
4. 灯效不持久化，断电即恢复；无需保存命令。
5. 不亮先查 USB 连接与设备是否被其他程序占用。
6. 映射存用户目录，卸载 hook 不会删映射。

## 参考文档

- `@references/patterns.md` — 8×8 点阵字库（A-Z/0-9）、调色板索引表、颜色表、点阵文件创作指南、翻滚帧原理。
- `@references/status-light.md` — 状态灯事件表、映射配置、hook 注册/卸载、排障。
- `@references/test-double_rgb.md` — 四色灯板到手测试指南（WorkBuddy 提示词 + 命令逐项测试）。

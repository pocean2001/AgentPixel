# AgentPixel — WS2812 灯板控制 Skill

用 USB（HID / CDC 双通道）控制 **WS2812 8×8（64 颗）灯板**：跑马、呼吸、彩虹、翻滚动画、字母数字、自定义点阵、整帧流高帧率动画、表情/字符集图标、会话状态灯（颜色 + 形状图标）。

也可作为 **WorkBuddy Skill** 安装：让 AI 助手直接点亮你的灯板。

```
python scripts/led_control.py mode BREATH GREEN 128      # 绿色呼吸
python scripts/led_control.py char A BLUE 200            # 蓝色字母 A
python scripts/led_control.py stream comet 60            # 60fps 彗星整帧流
python scripts/status_icon_show.py cycle 1.2 5           # 状态图标轮播(带板型握手)
python scripts/status_light.py install                   # 注册会话状态灯 hook
```

## 硬件与固件

| 项 | 说明 |
|---|---|
| 灯板 | WS2812 8×8 = 64 颗（VID:PID `0C21:0130`） |
| USB | MI_00 = HID（VibeKey 64B 帧），MI_01 = CDC-ACM（AT 指令） |
| 刷新 | 64 颗整帧 1.9ms；256 颗 7.4ms |

> 主控芯片与固件工程细节不在本仓库范围内。

**固件版本要求**：基础模式/图案/翻滚需 FW≥1.1；整帧流（stream / stream_scroll / 状态图标）需 **FW≥2.1-STREAM**（HID 0x14 命令）。配套固件工程暂未随本仓库发布。

其他板级（通过握手/`--board` 自动适配）：

| 板级 | 形态 | 说明 |
|---|---|---|
| `square_8_8` | 8×8 阵列（默认） | 全功能 |
| `singlerow_18` | 单列 18 颗 | 线形跑马，无点阵类命令 |
| `rgbw_4pwm` / `double_rgb` | 4 路 PWM 直驱 RGBW | 固件自主 `fx` 动画（心跳/渐变/变色呼吸等），无点阵缓冲 |

## 安装

```bash
pip install -r requirements.txt      # hidapi + pyserial
python scripts/led_control.py info   # 灯板在线会返回 FW/PIXELS/MODE
```

依赖缺失时命令会直接给出可复制的 pip 提示。**仅装 pyserial（无 hidapi）时 CDC 通道可用**（基础模式/颜色/亮度/info），但字模/图案/翻滚/帧写入/整帧流/状态图标这类需要 HID 帧的功能不可用。

### 作为 WorkBuddy Skill

两种方式任选：

1. **技能市场上传**：把本仓库打包 zip 上传到 WorkBuddy 技能市场（或从 Release 下载 `agent-pixel.zip`）；
2. **手动安装**：整个目录拷贝到 `~/.workbuddy/skills/agent-pixel/`。

安装后在 WorkBuddy 里直接说"灯板显示笑脸"即可。

### 作为 Codex / 独立 CLI

```bash
# 1. 装依赖 + 确认灯板
pip install -r requirements.txt
python scripts/led_control.py info

# 2. 注册会话状态灯 hook（Codex hooks.json 自动写入，幂等，带备份）
python scripts/status_light.py install
python scripts/status_light.py show          # 查看当前映射
python scripts/status_light.py set idle mode BREATH GREEN 72
```

- hook 注册使用 **PATH 上的 python/pythonw**（可用环境变量 `AGENTPIXEL_PYTHON` 指定解释器）；Python 升级/移动后重跑 `install` 即可刷新。
- Codex 会话里 agent 可直接调用 `python scripts/led_control.py <命令>` 控制灯板。
- 卸载：`python scripts/status_light.py uninstall`。

### 下载

GitHub Release 提供：① `agent-pixel-hook.exe`（Windows x64，hook 原生二进制）② `agent-pixel.zip`（WorkBuddy skill 上传包）。放入 `~/.workbuddy/agent-pixel/bin/` 后重跑 `install` 即切换到原生 hook。

## 能力速查

| 需求 | 命令 |
|---|---|
| 基础模式（跑马/呼吸/彩虹/扫描等 10 种） | `mode <模式> [颜色] [亮度]` |
| 内置图案（心/星/笑脸等 8 种） | `shape <形状> [颜色] [亮度]` |
| 字母数字 | `char <字符> [颜色] [亮度]` |
| 翻滚动画（固件 8 帧自主播放） | `scroll <方向> <源> [速度ms] [颜色]` |
| 七彩跑马 / 幻彩呼吸 | `rainbow` / `rainbow_breath` |
| **整帧流动画**（上位机逐帧，60fps+） | `stream <slide\|comet\|breath> [fps]` |
| 整帧流滚动 | `stream_scroll <源> [fps] [颜色] [left\|right]` |
| 创作帧序列 | `load <点阵文件> <槽位>` + `frame` |
| 状态灯（hook 联动） | `status_light.py install / set / show` |
| 状态形状图标（▶‖■✕⚠…） | `status_icon_show.py show/cycle` |

颜色：名称（`RED/GREEN/CYAN/...`）、`0xRRGGBB` 或 `R,G,B`；亮度 0–255。

## 整帧流（STREAM）与帧率

固件只做"哑渲染"，每帧画面由上位机计算（曲线/dither/动画全在 Python 侧，改效果不重烧固件）。HID `0x14` 命令，每包 60B 有效载荷，帧齐自动刷出，支持无限连续流。实测（全 ACK 校验）：

| 场景 | 实测帧率 | 瓶颈 |
|---|---|---|
| 64 颗 @60fps 定速 | 60.0 | — |
| 64 颗 全速 | 170–246 | Python hidapi 每包 ~0.5ms（固件侧 ~500fps） |
| 256 颗 全速 | 135.6 | 整帧刷写 7.4ms 硬顶 |

## 状态灯（Agent 会话联动）

两种 hook 实现：

| | 原生二进制（推荐） | Python 回退 |
|---|---|---|
| 依赖 | 无（单 exe） | python + hidapi |
| 冷启动 | ~40ms | ~150ms |
| 黑框 | 无（GUI 子系统） | pythonw 规避 |

`status_light.py install` 自动探测：按序找环境变量 `AGENTPIXEL_HOOK_EXE`、`skill bin/`、仓库 `bin/`、`~/.workbuddy/agent-pixel/bin/` 里的 `agent-pixel-hook.exe`，找到即注册原生 hook；找不到回退 Python。仓库仅发行预编译二进制 [`bin/agent-pixel-hook.exe`](bin/agent-pixel-hook.exe)（Windows x64，GUI 子系统，不依赖 Python/Rust 工具链）。



`status_light.py install` 注册 hook 后，WorkBuddy/Codex 的会话事件自动驱动灯效：`SessionStart/UserPromptSubmit/PreToolUse/PostToolUse/Stop/SessionEnd` → `running/busy/waiting/idle/offline`。映射存 `~/.workbuddy/agent-pixel/status_map.json`，`set` 命令改映射，支持按板级切换默认值、同状态去重、idle 优先级保持。

在灯色之外叠加**形状图标**：`status_icon_show.py` 先握手识别板型（INFO 读板标识 + STREAM probe），square_8_8 显示图标，其他板级自动降级纯色，多板同插自动选目标。10 个内置图标（运行▶/暂停‖/停止■/忙⧗/等待？/错误✕/警告⚠/成功✔/空闲○/启动⚡），映射配置在 `~/.workbuddy/agent-pixel/status_icons.json`。

## 文档

- [`SKILL.md`](SKILL.md) — 完整能力说明（WorkBuddy Skill 定义）
- [`references/protocol.md`](references/protocol.md) — HID VibeKey 帧格式、CDC AT 命令全集、0x14 STREAM 协议
- [`references/patterns.md`](references/patterns.md) — 8×8 点阵字库、调色板、点阵文件创作
- [`references/status-light.md`](references/status-light.md) — 状态灯事件表与 hook 注册

## License

[MIT](LICENSE)

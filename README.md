# AgentPixel — LED 灯板控制 Skill

用 USB 控制 **AgentPixel LED 灯板**：跑马、呼吸、彩虹、翻滚动画、字母数字、自定义点阵、整帧刷新高帧率动画、表情/字符集图标、会话状态灯（颜色 + 形状图标）。

也可作为 **WorkBuddy Skill** 安装：让 AI 助手直接点亮你的灯板。

```
python scripts/led_control.py mode BREATH GREEN 128      # 绿色呼吸
python scripts/led_control.py char A BLUE 200            # 蓝色字母 A
python scripts/led_control.py stream comet 60            # 60fps 彗星整帧刷新
python scripts/status_icon_show.py cycle 1.2 5           # 状态图标轮播(带板型识别)
python scripts/status_light.py install                   # 注册会话状态灯 hook
```

## 支持的板子

| 项 | 说明 |
|---|---|
| 点阵板 | `square_8_8`（8×8 阵列 64 颗，默认）、`singlerow_18`（单列 18 颗） |
| 四色板 | `rgbw_4pwm` / `double_rgb`（RGBW 四通道，无点阵缓冲） |
| 连接 | USB 即插即用，自动识别板型 |

> 主控芯片与底层实现细节不在本仓库范围内。

整帧刷新、状态图标等能力由板型决定，连接时自动识别；不支持的板子会给出提示而不是失败。

## 安装

```bash
pip install -r requirements.txt      # 装依赖
python scripts/led_control.py info   # 灯板在线会返回板子信息
```

依赖缺失时命令会直接给出可复制的 pip 提示。装齐依赖可解锁全部能力。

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

GitHub Release 提供：① `agent-pixel-hook.exe`（Windows x64，状态灯原生程序）② `agent-pixel.zip`（WorkBuddy skill 上传包）。放入 `~/.workbuddy/agent-pixel/bin/` 后重跑 `install` 即切换到原生 hook。

## 能力速查

| 需求 | 命令 |
|---|---|
| 基础模式（跑马/呼吸/彩虹/扫描等 10 种） | `mode <模式> [颜色] [亮度]` |
| 内置图案（心/星/笑脸等 8 种） | `shape <形状> [颜色] [亮度]` |
| 字母数字 | `char <字符> [颜色] [亮度]` |
| 翻滚动画（下发一次即持续播放） | `scroll <方向> <源> [速度ms] [颜色]` |
| 七彩跑马 / 幻彩呼吸 | `rainbow` / `rainbow_breath` |
| **整帧刷流动画**（上位机逐帧，60fps+） | `stream <slide\|comet\|breath> [fps]` |
| 整帧流滚动 | `stream_scroll <源> [fps] [颜色] [left\|right]` |
| 创作帧序列 | `load <点阵文件> <槽位>` + `frame` |
| 状态灯（hook 联动） | `status_light.py install / set / show` |
| 状态形状图标（▶‖■✕⚠…） | `status_icon_show.py show/cycle` |
| 四色灯板设色 / 灯效 | `rgbw` / `channel` / `fx` |

颜色：名称（`RED/GREEN/CYAN/...`）、`0xRRGGBB` 或 `R,G,B`；亮度 0–255。

## 整帧刷新与帧率

每帧画面由上位机计算，板子收到一帧刷一帧；渐变曲线、动画逻辑随时可改。实测（全帧确认）：

| 场景 | 实测帧率 | 瓶颈 |
|---|---|---|
| 64 颗 @60fps 定速 | 60.0 | — |
| 64 颗 全速 | 170–246 | 上位机性能 |
| 256 颗 全速 | 135.6 | 板子刷写上限 |

人眼 >60fps 无意义，常规用 30~60fps；高帧率主要给细腻渐变/视频用。

## 状态灯（Agent 会话联动）

两种 hook 实现：

| | 原生程序（推荐） | Python 回退 |
|---|---|---|
| 依赖 | 无（单个 exe） | Python 环境 |
| 冷启动 | ~40ms | ~150ms |
| 弹窗 | 无 | 自动规避 |

`status_light.py install` 自动探测：按序找环境变量 `AGENTPIXEL_HOOK_EXE`、`skill bin/`、仓库 `bin/`、`~/.workbuddy/agent-pixel/bin/` 里的 `agent-pixel-hook.exe`，找到即注册原生 hook；找不到回退 Python。仓库仅发行预编译二进制 [`bin/agent-pixel-hook.exe`](bin/agent-pixel-hook.exe)（Windows x64，不依赖 Python/Rust 工具链）。

`status_light.py install` 注册 hook 后，WorkBuddy/Codex 的会话事件自动驱动灯效：`SessionStart/UserPromptSubmit/PreToolUse/PostToolUse/Stop/SessionEnd` → `running/busy/waiting/idle/offline`。映射存 `~/.workbuddy/agent-pixel/status_map.json`，`set` 命令改映射，支持按板级切换默认值、同状态去重、idle 优先级保持。手动下发灯效会自动暂停 hook 状态灯，说"恢复状态灯联动"或跑 `status_light.py enable` 即可接管。

在灯色之外叠加**形状图标**：`status_icon_show.py` 先识别板型，点阵板显示图标，其他板级自动降级纯色，多板同插自动选目标。10 个内置图标（运行▶/暂停‖/停止■/忙⧗/等待？/错误✕/警告⚠/成功✔/空闲○/启动⚡），映射配置在 `~/.workbuddy/agent-pixel/status_icons.json`。

## 文档

- [`SKILL.md`](SKILL.md) — 完整能力说明（WorkBuddy Skill 定义）
- [`references/patterns.md`](references/patterns.md) — 8×8 点阵字库、调色板、点阵文件创作
- [`references/status-light.md`](references/status-light.md) — 状态灯事件表与 hook 注册
- [`references/test-double_rgb.md`](references/test-double_rgb.md) — 四色灯板到手测试指南（另有自包含 HTML 版可直接发送）
- `references/test-double_rgb.html` — 同上，单文件 HTML，可直接单独发送

## License

[MIT](LICENSE)

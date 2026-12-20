# 状态灯参考（WorkBuddy / Codex 会话状态 → 灯效）

## 架构

```
WorkBuddy / Codex 事件 hook
        │  --agent <wb|codex> --event <事件名>
        ▼
scripts/status_light.py
  1) 事件 → 状态（WB_EVENTS / CODEX_EVENTS）
  2) 状态 → 灯效串（~/.workbuddy/agent-pixel/status_map.json 的 map）
  3) 灯效串交给 led_control.run() → HID/CDC 通道下发
```

设计要点：
- **不用进程轮询**：进程在 ≠ 在干活，只有事件 hook 知道忙/闲。
- **hook 全程静默、退出码恒 0**：灯板没插/固件没烧都不能卡住 Agent。排障设 `AGENT_PIXEL_HOOK_DEBUG=1` 才输出。
- **pythonw.exe 拉起**：GUI 程序拉起的钩子用 python.exe 会弹黑框，脚本自动选 pythonw。

## 事件 → 状态表

| 事件 | WorkBuddy | Codex |
|---|---|---|
| SessionStart | running | running |
| UserPromptSubmit | busy | busy |
| PreToolUse | busy | busy |
| PostToolUse | busy | busy |
| Notification | waiting | waiting |
| PermissionRequest | — | waiting |
| PreCompact | — | busy |
| SubagentStart/Stop | — | busy |
| Stop | idle | idle |
| SessionEnd | — | offline |

Qoder 无标准 hooks 文件，用 `status_light.py --agent qoder --state <状态>` 手动/自行接入。

## 状态 → 灯效映射

配置文件：`~/.workbuddy/agent-pixel/status_map.json`（用户态，升级 skill 不覆盖）。

```json
{
  "enabled": true,
  "channel": "auto",
  "board": "double_rgb",
  "map_board": "double_rgb",
  "brightness": 96,
  "pixels": null,
  "dedupe_sec": 2,
  "idle_hold_sec": 600,
  "map": {
    "running": "fx BLINK 5 0 255 RED",
    "busy": "fx BLINK 5 0 255 RED",
    "waiting": "fx BLINK 40 0 200 CYAN",
    "idle": "fx BREATH 150 0 200 GREEN",
    "offline": "off"
  },
  "last_state": "idle",
  "last_ts": 1734200000
}
```

`map` 的值就是 `led_control.py` 的参数串，可填任何命令（mode / shape / char / scroll / rainbow / rainbow_breath / off）。脚本自动补齐未指定的 `--channel` / `--board` / `--bright`，显式写的优先。`channel` 默认 `auto`（HID 优先，找不到退化 CDC）。

**板级**：`board` 可选 `square_8_8`（8×8 阵列 64 颗）、`singlerow_18`（单列 18 颗）、`rgbw_4pwm` / `double_rgb`（4 路 PWM 直驱 RGBW，4 通道）。每次下发自动带 `--board`，由板级定义决定颗数。当前配置 `board=double_rgb`（当前这块 4PWM 板的正式板级名）。`pixels` 默认 `null` = 跟随板级颗数。注意 `singlerow_18` 不支持图案/字模/翻滚/帧写入与 `PATTERN` 模式；4PWM 板不支持全部 8×8 点阵类命令。

**默认映射随板级走**：`map_board` 记录当前 `map` 属于哪个板级。用 `set-board <板级>` 切换时自动把 `map` 重置为该板默认（并清去重状态），旧板自定义映射不会串到新板。若手动改了 `board` 而没动 `map_board`，`load_config` 会按新板级默认重建 `map`（用户自定义丢失是刻意的，防止灯效不兼容）。

| 状态 | 8x8/单列默认 | 4PWM 板默认（含 double_rgb） |
|---|---|---|
| running | `rainbow` | `fx BLINK 5 0 255 RED` 红色快闪 |
| busy | `rainbow` | `fx BLINK 5 0 255 RED` 红色快闪 |
| waiting | `mode BREATH CYAN 40` | `fx BLINK 40 0 200 CYAN` 青色慢闪 |
| idle | `mode BREATH GREEN 72 5` | `fx BREATH 150 0 200 GREEN` 绿色呼吸 |
| offline | `off` | `off` |

4PWM 板的默认用固件自主 `fx` 命令（HID 0x17 / CDC AT+FX），一次下发后固件 Tick 自主推进，**不占后台进程、上位机零轮询**。`fx` 的 speed 参数 = 周期×20ms（5→100ms 快闪，150→3s 呼吸）。

**长时灯效机制**：`rainbow` / `rainbow_breath` 由后台进程（pythonw，无窗口）持续刷帧，`led_control.py --duration 0` 表示无限循环；PID 与状态记录在 `~/.workbuddy/agent-pixel/effect.pid`。启动时 600ms 亮度淡入（`--fade` 可调），状态切换进场柔和无闪动。切换到其他状态时自动 taskkill 旧进程；同状态且进程存活时跳过（连续 Stop 事件不会反复重启）。其他效果（mode/scroll 等）是固件自主播放的一次性命令，不占后台进程。

`rainbow` 的效果：单颗灯沿 8×8 四边顺时针绕圈，颜色随时间循环（七彩），固件 SINGLE 模式实现，无残影。
`rainbow_breath` 是 8x8 板的旧空闲映射；当前 8x8 默认 `mode BREATH GREEN 72 5`（绿色单色慢呼吸，grade 5=6400ms），4PWM 板默认 `fx BREATH 150 0 200 GREEN`（3s）。grade 4/5 需固件 2026-12-15 及以后版本（kBreathMs 扩到 6 档），旧固件 grade>3 会回落 3400ms 档。

状态别名：`run/start→running`，`work/working→busy`，`wait→waiting`，`done/stop/free→idle`，`off/end→offline`。

## 命令

```bash
# 注册/卸载 hooks（幂等；只增删自己的组，不动现有 hook；改前备份 .bak-agent-pixel）
python scripts/status_light.py install
python scripts/status_light.py uninstall

# 查/改映射
python scripts/status_light.py show
python scripts/status_light.py set-board double_rgb         # 切板级并重置为该板默认映射
python scripts/status_light.py set idle mode BREATH RED 60
python scripts/status_light.py set running scroll right STAR 100 RANDOM
python scripts/status_light.py set offline shape SMILE BLUE 80   # 结束时也别熄灯, 显示笑脸

# 手动触发（会更新 last_state，与 hook 去重一致）
python scripts/status_light.py apply busy

python scripts/status_light.py enable
python scripts/status_light.py disable
```

## 去重机制

同状态在 `dedupe_sec`（默认 2 秒）内重复触发会跳过。原因：一次用户提示会连续触发 UserPromptSubmit + 多次 PreToolUse/PostToolUse，若不去重，跑马灯会被反复重置成第一帧，看起来"卡住"。

## 状态优先级（idle 最低）

手动运行 `led_control.py` 命令行**成功下发**后，会写 `~/.workbuddy/agent-pixel/manual_hold.json` 时间戳。之后 `idle_hold_sec`（默认 600 秒）内，hook 触发的 **idle 被跳过**（"手动灯效保持中"），手动设置的灯效不被覆盖。

- busy / running / waiting 等更高优先级状态生效时**自动解除保持**（下次 Stop 后 idle 恢复自动切换）。
- `status_light.py apply <state>` 显式测试**不受窗口限制**（bypass_hold）。
- 调整窗口：`status_map.json` 加 `"idle_hold_sec": 秒`（0 = 关闭保持机制）。

### 手动灯效 → hook 状态灯自动暂停（v1.3.1 起）

命令行直调 `led_control.py` 的灯效命令（off/mode/fx/rgbw/channel/shape/rainbow/rainbow_breath/char/draw/load/frame/stream/stream_scroll/scroll）会**自动把 `status_map.json` 的 `enabled` 置 false**——hook 状态灯整体暂停（所有状态都让路，不限时），手动灯效不被任何 hook 事件覆盖。命令行会提示 `hook 状态灯已自动暂停 (恢复: python status_light.py enable)`。

- 恢复：`python status_light.py enable`（会同时清掉 manual_hold 保持窗口，启用即刻接管）。
- `info` / `version` / `boards` 纯查询不触发暂停。
- `status_light.py` 内部复用 `led_control.run()` 下发映射灯效不走此逻辑（`_MANUAL` 标志区分），不会自暂停。

## 排障

| 现象 | 原因 / 处理 |
|---|---|
| 注册后灯板没反应 | 先 `apply busy` 手动测；通则是 hook 没触发，检查 `~/.workbuddy/settings.json` 的 hooks 里是否有 `agent-pixel-status-light` 组 |
| 钩子不触发但手动 apply 正常 | 事件名对不上——见上方事件表；或 WorkBuddy 未重载 settings.json（重启会话） |
| 灯效每个工具调用都重置 | 调大 `dedupe_sec`（如 5）；或把 busy 从 `rainbow` 换成静态 `shape` |
| 看不到 hook 输出 | 正常（静默设计）。排障设 `AGENT_PIXEL_HOOK_DEBUG=1` |
| 会话结束灯还亮 | 事件机制限制：强杀进程/`Stop` 未触发时收不到 offline。手动 `apply offline` 或 `off` |
| scroll 状态灯没效果 | scroll 写帧仅 HID 支持——确认 `channel=hid`（默认即是） |
| 想彻底恢复默认映射 | 删掉 `~/.workbuddy/agent-pixel/status_map.json`，下次自动用内置默认 |

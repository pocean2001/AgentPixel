# AgentPixel double_rgb 板 · 到手测试指南

> 适用板子: **double_rgb**（四路 RGBW 灯板，USB 即插即用）。
> 全文只讲板型与可观察现象，不涉及芯片、固件或内部协议细节。

## Quickstart · 在 WorkBuddy 里直接说（推荐）

无需记命令——把下面提示词**逐条**粘贴给 WorkBuddy，观察板子反应。提示词里带上"double_rgb / 四路 RGBW 板"确保选对板型。

### 基础应用：把灯板配成 WorkBuddy 状态灯（先跑这组）

| 提示词 | 预期结果 |
|---|---|
| `把 AgentPixel 配置成 WorkBuddy 状态灯，装上 hook 并启用` | 配置成功；之后会话事件自动驱动灯板 |
| `模拟 busy 状态给我看` | 红色快闪 |
| `切换到 idle 看看` | 绿色呼吸 |
| `把状态灯停掉，我要手动控制灯` | 状态灯整体让路，手动灯效不会被覆盖 |
| `恢复状态灯联动` | 重新启用，下次事件恢复自动切换 |

### 其他快速测试（确认灯板与灯效）

| 提示词 | 预期结果 |
|---|---|
| `读一下 AgentPixel 板子的信息，是什么板型？` | 回报 `double_rgb` 板已连接、四路通道就绪 |
| `把 double_rgb 板点亮红灯` | 红色常亮 |
| `把灯设成蓝色呼吸，周期 3 秒` | 蓝色缓慢呼吸（3 秒一轮） |
| `依次点亮红、绿、蓝、白四个通道，每个亮 1 秒` | 四通道依次流过后保持最后状态 |
| `把 8 种灯效都跑一遍，每种 3 秒` | 常亮→快闪→呼吸→彩虹循环等依次切换 |
| `现在把灯全关掉` | 四灯全灭 |

**注意事项**：
- 手动灯效命令（含上面这些）会自动暂停状态灯联动，板子不再被会话状态覆盖——这是预期行为；要恢复自动联动，说 `恢复 AgentPixel 状态灯联动`。
- 模拟 busy / idle 前若处于暂停态会直接跳过，必须先"恢复状态灯联动"。
- 板型名用 `double_rgb`（或"四路 RGBW 板"），别用其他名字。

## Advanced · 脚本命令逐项测试

以下命令在 `scripts/` 目录下执行。准备：

```bash
pip install hidapi
cd <skill目录>/scripts        # 或 AgentPixel 仓库 scripts/
```

- 板子 USB 插入即上电；上电瞬间四灯会全亮一下（自检），属正常。
- 所有命令都带 `--board double_rgb`，命令里的颜色即看到的物理颜色。

### 1. 连接自检

```bash
python led_control.py --board double_rgb info
python led_control.py --board double_rgb version
```

**预期**：有板子信息输出即表示已连上；读到的板型为 `double_rgb`，四路通道就绪。

✗ 若没有输出：换 USB 口；关掉其他占用灯板的程序后重试。

### 2. 四通道独立测试（rgbw / channel）

```bash
# 逐通道点亮，每条执行后目测对应颜色常亮
python led_control.py --board double_rgb rgbw 255,0,0,0    # 红亮
python led_control.py --board double_rgb rgbw 0,255,0,0    # 绿亮
python led_control.py --board double_rgb rgbw 0,0,255,0    # 蓝亮
python led_control.py --board double_rgb rgbw 0,0,0,255    # 白亮
```

**预期**：每条命令回显 `已设 4 路 PWM: R=.. G=.. B=.. W=.. 亮度=255`，对应颜色常亮。

单通道调试（级别 0..255）：

```bash
python led_control.py --board double_rgb channel 1 255     # 逻辑绿全亮
```

**预期**：`已设通道 1 = 255 亮度=255`，绿灯常亮。通道号 = 逻辑序 0=红 1=绿 2=蓝 3=白。

### 3. 灯效自主动画（下发一次即可持续播放）

| 命令 | 预期现象 |
|---|---|
| `fx STATIC 0 0 255 RED` | 红色常亮 |
| `fx BLINK 5 0 255 RED` | 红色快闪（约 100ms 一轮） |
| `fx BREATH 150 0 255 BLUE` | 蓝色呼吸，约 3 秒一轮 |
| `fx BREATH 75 0 200 GREEN` | 绿色呼吸，约 1.5 秒一轮 |
| `fx STROBE 10 0 255 WHITE` | 白色频闪 |
| `fx HEARTBEAT 75 0 255 RED` | 红色心跳（双搏动）节奏 |
| `fx CROSSFADE 150 0 255 RED BLUE` | 红⇄蓝渐变，约 3 秒一轮 |
| `fx HUECYCLE 150 0 255` | 彩虹色循环轮转 |

每条成功回显：`ACK status=0` 和 `已设 FX <模式> ...`。
**颜色校验**：`fx BREATH 150 0 255 BLUE` 的两个颜色都应是蓝色——若出现红色，说明颜色写错了位置。

### 4. 状态灯（可选）

```bash
python status_light.py install          # 注册 WorkBuddy hook（幂等，自动备份）
python status_light.py apply busy       # 手动测: 红快闪
python status_light.py apply idle       # 绿呼吸
```

**预期**：`apply busy` → 红色快闪；`apply idle` → 绿色呼吸。之后 hook 随会话事件自动切换。

**手动灯效与状态灯的互斥**：命令行直调任何灯效命令（off/fx/rgbw/mode 等）会自动暂停状态灯（提示 `hook 状态灯已自动暂停`），手动效果不被覆盖；恢复：

```bash
python status_light.py enable
```

### 5. 收尾

```bash
python led_control.py --board double_rgb off
python led_control.py --board double_rgb info
```

**预期**：`off` 回显 `OK`；四灯全灭。

### 6. 快速排障

| 现象 | 处理 |
|---|---|
| info 无输出 | 检查依赖是否安装、灯板是否被其他程序占用；换 USB 口重试 |
| 灯效命令提示"需要四路 RGBW 板级" | 命令漏了 `--board double_rgb` |
| 颜色红绿蓝错位 | 板型没写对；用 `--board double_rgb` 即可，不要手动改线 |
| 状态灯一直不亮 | 手动灯效会自动暂停状态灯；跑 `status_light.py enable` 恢复 |
| 灯效下发失败 | 先拔掉其他同类灯板，只留 double_rgb 再试 |

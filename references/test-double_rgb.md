# AgentPixel double_rgb 板 · 到手测试指南

> 适用板子: double_rgb（CH582F 四路 PWM 直驱 4 颗 LED：R/G/B/W，USB HID）。
> 全部命令均已上板实测（2026-12-20, FW 1.1-4PWM）。预期输出为实录原文，可直接对照。

## 0. 准备

```bash
pip install hidapi
cd <skill目录>/scripts        # 或 AgentPixel 仓库 scripts/
```

- 板子 USB 插入即上电；上电瞬间四灯会全亮一下（自检），属正常。
- 本指南所有命令都带 `--board double_rgb`（该板级已含 G/B 物理接线对调修正，命令里的颜色即物理颜色）。

## 1. 握手自检（板子识别）

```bash
python led_control.py --board double_rgb info
python led_control.py --board double_rgb version
```

**预期**（关键字段逐项核对）：

```
INFO: FW=1.1-4PWM VER=1.1 CAPS=41 PIXELS=4 MODE=0 PARAM=0 BRIGHT=255 CH=4 DUTY=0,0,0,0
```

| 字段 | 合格值 | 含义 |
|---|---|---|
| FW / VER | `1.1-4PWM` / `1.1` | 固件版本（FX 动画要求 ≥1.1） |
| CAPS | `41` (0x41) | bit0=FX 自主动画 ✓ bit6=RGB ✓ |
| PIXELS / CH | `4` / `4` | 四路通道在位 |

✗ 若 info 无输出：换 USB 口 / 检查是否有其他程序占用 HID（关闭 VibeKey/AgentPixel 相关 hook 后重试）。

## 2. 四通道独立测试（rgbw / channel）

```bash
# 逐通道点亮，每条执行后目测对应颜色常亮
python led_control.py --board double_rgb rgbw 255,0,0,0    # 红亮
python led_control.py --board double_rgb rgbw 0,255,0,0    # 绿亮
python led_control.py --board double_rgb rgbw 0,0,255,0    # 蓝亮
python led_control.py --board double_rgb rgbw 0,0,0,255    # 白亮
```

**预期**：每条命令回显 `已设 4 路 PWM: R=.. G=.. B=.. W=.. 亮度=255`，且 INFO 里 `DUTY=` 对应通道为 255（DUTY 显示的是固件原始通道序，绿/蓝位置与物理对调是**正常的**——remap 在上位机板级处理）。

单通道调试（级别 0..255）：

```bash
python led_control.py --board double_rgb channel 1 255     # 逻辑绿全亮
```

**预期**：`已设通道 1 = 255 亮度=255`，绿灯常亮。通道号 = 逻辑序 0=红 1=绿 2=蓝 3=白。

## 3. FX 自主动画（固件端自主推进，下发一次即可）

| 命令 | 预期现象 |
|---|---|
| `fx STATIC 0 0 255 RED` | 红色常亮 |
| `fx BLINK 5 0 255 RED` | 红色快闪（周期 = speed×20ms，5→100ms） |
| `fx BREATH 150 0 255 BLUE` | 蓝色呼吸，周期 3 秒（150×20ms） |
| `fx BREATH 75 0 200 GREEN` | 绿色呼吸，周期 1.5 秒 |
| `fx STROBE 10 0 255 WHITE` | 白色频闪 |
| `fx HEARTBEAT 75 0 255 RED` | 红色心跳（双搏动）节奏，周期 1.5s |
| `fx CROSSFADE 150 0 255 RED BLUE` | 红⇄蓝渐变，周期 3s |
| `fx HUECYCLE 150 0 255` | 彩虹色循环轮转（hue 速度 ≈ speed×0.7°/s） |

每条成功回显：`ACK status=0` + `已设 FX <模式> speed=..(hue=..) 亮度=.. 色A=(..) 色B=(..)`。
**色A/色B 校验**：`fx BREATH 150 0 255 BLUE` 两色都应是 `(0, 0, 255)`——若色A 变红，说明把颜色写进了 hue 槽（hue=0 才是"不换色"）。

## 4. 状态灯（hook 联动，可选）

```bash
python status_light.py install          # 注册 WorkBuddy hook（幂等，自动备份）
python status_light.py apply busy       # 手动测: 红快闪
python status_light.py apply idle       # 绿呼吸
```

**预期**：`apply busy` → 红色快闪（fx BLINK RED）；`apply idle` → 绿色呼吸（fx BREATH GREEN）。之后 hook 随会话事件自动切换。

**手动灯效与状态灯的互斥（v1.3.1 起）**：命令行直调任何灯效命令（fx/rgbw/mode/off 等）会自动暂停 hook 状态灯（提示 `hook 状态灯已自动暂停`），手动效果不被覆盖；恢复：

```bash
python status_light.py enable
```

## 5. 收尾

```bash
python led_control.py --board double_rgb off
python led_control.py --board double_rgb info
```

**预期**：`off` 回显 `OK`；INFO `MODE=0 ... DUTY=0,0,0,0` 四灯全灭。

## 6. 快速排障

| 现象 | 处理 |
|---|---|
| info 无输出 | hidapi 未装 / 被占用；`pip install hidapi`，关掉其他占用方重插 |
| fx 提示"需要 4路PWM 板级" | 命令漏了 `--board double_rgb` |
| 颜色不对（红绿蓝错位） | 板级没写对；`--board double_rgb` 已内置 G/B 修正，不要用 rgbw_4pwm 名字手动改线 |
| 状态灯一直不亮 | `status_map.json` 的 `enabled` 是否为 false（手动命令会自动暂停）；`status_light.py enable` |
| hook 报"未声明 RGB 能力" | 在线的不是本板（VibeKey VK1 旧固件无 bit6）——拔掉其他同 VID 设备再试 |

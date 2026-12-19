#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""square_8_8 状态图标库: 用 8x8 形状图标指示会话状态(箭头=运行/双杠=暂停/方框=停止...).
- ICONS: 10 个状态图标点阵 (1=亮)
- DEFAULT_MAP: 状态 -> {icon, color, bright} 默认映射
- 配置文件 ~/.workbuddy/agent-pixel/status_icons.json 可覆盖映射(换图标/换色/亮度);
  没有则首次生成默认配置. 与 status_light 的 status_map.json(纯灯色)平行:
  icon=null 时退化为纯灯色显示, 与旧行为兼容.
板型适配: 图标仅 square_8_8(FW>=2.1-STREAM) 支持; 其他板级降级纯色(见 stream_status_icons.py).
"""
import json, os

ICONS = {
    # 运行 ▶ 实心右指三角
    "RUN": [
        "00000000", "00010000", "00011000", "00011100",
        "00011100", "00011000", "00010000", "00000000"],
    # 暂停 ‖ 双竖杠
    "PAUSE": [
        "00000000", "01100110", "01100110", "01100110",
        "01100110", "01100110", "01100110", "00000000"],
    # 停止 ■ 实心方框
    "STOP": [
        "00000000", "01111110", "01111110", "01111110",
        "01111110", "01111110", "01111110", "00000000"],
    # 忙碌 ⧗ 沙漏
    "BUSY": [
        "11111111", "01111110", "00011000", "00011000",
        "00011000", "01111110", "11111111", "00000000"],
    # 等待 ? 问号
    "WAIT": [
        "00111000", "01000100", "00000100", "00001000",
        "00011000", "00000000", "00011000", "00000000"],
    # 错误 ✕ 粗叉
    "ERROR": [
        "10000001", "11000011", "01100110", "00111100",
        "00111100", "01100110", "11000011", "10000001"],
    # 警告 ⚠ 实心三角+暗叹号
    "WARN": [
        "10000001", "11011011", "11011011", "11100111",
        "11100111", "11111111", "00000000", "00000000"],
    # 成功 ✔ 对勾
    "OK": [
        "00000000", "00000011", "00000110", "00001100",
        "01111000", "00110000", "00000000", "00000000"],
    # 空闲 ○ 空心圆
    "IDLE": [
        "00111100", "01000010", "10000001", "10000001",
        "10000001", "10000001", "01000010", "00111100"],
    # 启动 ⚡ 闪电
    "BOOT": [
        "00011000", "00110000", "01111100", "00011000",
        "00110000", "01100000", "00000000", "00000000"],
}

# 默认状态映射: 与 status_light 的 5 事件态对齐 + 扩展.
# icon=null -> 纯色显示(与旧 status_map.json 行为一致); color 也可用 R,G,B.
DEFAULT_MAP = {
    "running": {"icon": "RUN",   "color": "GREEN",  "bright": 96},
    "busy":    {"icon": "BUSY",  "color": "ORANGE", "bright": 96},
    "waiting": {"icon": "WAIT",  "color": "CYAN",   "bright": 96},
    "paused":  {"icon": "PAUSE", "color": "YELLOW", "bright": 96},
    "stop":    {"icon": "STOP",  "color": "RED",    "bright": 96},
    "idle":    {"icon": "IDLE",  "color": "GREEN",  "bright": 60},
    "error":   {"icon": "ERROR", "color": "RED",    "bright": 100},
    "warn":    {"icon": "WARN",  "color": "YELLOW", "bright": 96},
    "ok":      {"icon": "OK",    "color": "GREEN",  "bright": 96},
    "boot":    {"icon": "BOOT",  "color": "BLUE",   "bright": 96},
}

NAMED = {
    "RED": (255, 0, 0), "GREEN": (0, 255, 0), "BLUE": (0, 0, 255),
    "YELLOW": (255, 255, 0), "CYAN": (0, 255, 255), "MAGENTA": (255, 0, 255),
    "WHITE": (255, 255, 255), "ORANGE": (255, 165, 0),
}

CFG_PATH = os.path.join(os.path.expanduser("~"), ".workbuddy", "agent-pixel",
                        "status_icons.json")


def load_config():
    """读配置; 没有则写默认配置再返回. 返回 dict(board, brightness, map)."""
    if os.path.isfile(CFG_PATH):
        try:
            with open(CFG_PATH, encoding="utf-8") as f:
                cfg = json.load(f)
            # 合并新增默认状态(保留用户已改的)
            merged = dict(DEFAULT_MAP)
            merged.update(cfg.get("map") or {})
            cfg["map"] = merged
            return cfg
        except Exception as e:
            print("配置读取失败(%s), 用默认映射" % e)
    cfg = {"board": "square_8_8", "brightness": 96, "map": dict(DEFAULT_MAP)}
    try:
        os.makedirs(os.path.dirname(CFG_PATH), exist_ok=True)
        with open(CFG_PATH, "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)
        print("已生成默认配置:", CFG_PATH)
    except OSError:
        pass
    return cfg


def resolve_color(color):
    """'GREEN' / 'R,G,B' -> (r,g,b)."""
    if isinstance(color, (list, tuple)):
        return tuple(int(x) for x in color[:3])
    s = str(color).upper().strip()
    if s in NAMED:
        return NAMED[s]
    p = s.replace(" ", "").split(",")
    if len(p) == 3:
        return tuple(int(x) for x in p)
    raise ValueError("颜色无法解析: %r (用名称或 R,G,B)" % color)


def validate():
    errs = []
    for name, g in ICONS.items():
        if len(g) != 8:
            errs.append("%s: %d 行" % (name, len(g))); continue
        for i, row in enumerate(g):
            if len(row) != 8 or set(row) - {"0", "1"}:
                errs.append("%s 行%d: %r" % (name, i, row))
    return errs


def grid_to_rgb24(frame, rgb, bright=96):
    """8x8 点阵 + (r,g,b) -> 64*3 RGB24, 线性亮度缩放."""
    k = bright / 100.0
    r, g, b = int(rgb[0] * k), int(rgb[1] * k), int(rgb[2] * k)
    out = bytearray()
    for row in frame:
        for c in row:
            out += bytes((r, g, b)) if c == "1" else bytes((0, 0, 0))
    return bytes(out)


def ascii_preview(frame):
    return "\n".join("  " + row.replace("1", "█").replace("0", "·")
                     for row in frame)


if __name__ == "__main__":
    errs = validate()
    print("status_icons: %d 图标, 校验 %s" % (len(ICONS), "OK" if not errs else errs))
    for name in ("RUN", "PAUSE", "STOP"):
        print("\n[%s]" % name)
        print(ascii_preview(ICONS[name]))

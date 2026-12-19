#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""状态图标显示 (square_8_8 专用, 带板型握手).
流程: 枚举 0C21:0130 所有 HID -> 逐个 0x0B INFO 握手判板型 ->
  - board='4PWM'  -> rgbw_4pwm/double_rgb 板: 无点阵缓冲, 降级纯色 (0x15 SET_RGBW)
  - 其他 + STREAM probe(64) 过 -> square_8_8 (FW>=2.1-STREAM): 整帧流显示图标
  - 其他 + probe 不过 -> WS2812 但固件 <2.1-STREAM, 提示升级
用法:
  python scripts/status_icon_show.py list            列图标+当前映射
  python scripts/status_icon_show.py show <状态>     单显某状态 5s
  python scripts/status_icon_show.py cycle [秒/图标] [轮数]   轮播全部
配置: ~/.workbuddy/agent-pixel/status_icons.json (状态->图标/颜色/亮度)
"""
import sys, os, time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
try:
    import hid
except ImportError:
    sys.exit("缺少 hidapi: pip install hidapi pyserial  (CDC 通道不支持图标, 必须 HID)")
import led_control as lc
from status_icon8 import (ICONS, load_config, resolve_color, validate,
                          grid_to_rgb24, ascii_preview, CFG_PATH)


def probe_all():
    """握手枚举: 返回 [(h, path_tail, board_id, stream_ok)] (h 为已打开设备)."""
    found = []
    for d in hid.enumerate(lc.VID, lc.PID):
        if d.get("interface_number") != 0:
            continue
        h = hid.device()
        try:
            h.open_path(d["path"])
        except OSError:
            continue
        h.set_nonblocking(True)
        h.write(lc.frame(0x0B, b""))
        time.sleep(0.05)
        r = h.read(64, 200)
        if r and r[0] == 0x55:
            tag = bytes(r[15:19]).decode("ascii", "replace").strip("\x00 ").strip()
            board_id = "rgbw_4pwm" if tag == "4PWM" else "ws2812"
        else:
            h.close()
            found.append((None, str(d["path"][-12:]), "unknown", False))
            continue
        ok = False
        if board_id == "ws2812":
            ok = stream_probe(h, 64)
        found.append((h, str(d["path"][-12:]), board_id, ok))
    return found


def stream_probe(h, npx):
    """发一帧带 ACK 的空帧(调色板索引全 0), 验证 0x14 STREAM. 64B 分 2 包."""
    buf = bytes(npx)                          # npx 个索引 0 = 全灭空帧
    for off in range(0, len(buf), 60):
        fl = 0x04 if off == 0 else 0          # 首包带帧复位
        if off + 60 >= len(buf):
            fl |= 0x02                        # 末包帧齐回 ACK
        chunk = buf[off:off + 60].ljust(60, b"\0")
        h.write(lc.frame(0x14, bytes([fl]) + chunk))
    t = time.time()
    while time.time() - t < 0.4:
        r = h.read(64, 60)
        if r and r[0] == 0x55 and r[1] == 0x06:
            return True
    return False


def pick_target(found, cfg):
    """选 square_8_8 目标板; 返回 (h 或 None, 说明列表)."""
    lines = []
    tgt = None
    for h, tail, board_id, ok in found:
        if board_id == "rgbw_4pwm":
            lines.append("  [rgbw_4pwm/double_rgb] %s: 无点阵缓冲, 图标降级为纯色" % tail)
        elif board_id == "ws2812" and ok:
            lines.append("  [square_8_8] %s: FW>=2.1-STREAM, 图标整帧流 ✓" % tail)
            tgt = tgt or h
        elif board_id == "ws2812":
            lines.append("  [ws2812] %s: 固件 <2.1-STREAM, 无 STREAM, 不支持图标(请升级固件)" % tail)
        else:
            lines.append("  [unknown] %s: INFO 无应答" % tail)
    return tgt, lines


def send_state(h, state, ent, bright_default):
    """按映射发一个状态: 有 icon 显示图标, 无 icon 纯色全屏. 均为 RGB24 编码(enc=1)."""
    rgb = resolve_color(ent["color"])
    bright = int(ent.get("bright", bright_default))
    icon = ent.get("icon")
    if icon:
        if icon not in ICONS:
            print("  图标 %r 不存在, 可用: %s" % (icon, ", ".join(ICONS)))
            return False
        buf = grid_to_rgb24(ICONS[icon], rgb, bright)
    else:
        buf = bytes(rgb) * 64                     # 纯色整帧
    enc = 0x01                                    # RGB24
    for off in range(0, len(buf), 60):
        fl = enc | (0x04 if off == 0 else 0)      # 首包带帧复位
        chunk = buf[off:off + 60].ljust(60, b"\0")
        h.write(lc.frame(0x14, bytes([fl]) + chunk))
    return True


def off_all(h):
    """彻底收尾: 空帧清屏 + 模式复位 0(否则残留 PATTERN 任务会重新画旧帧)."""
    h.write(lc.frame(0x14, bytes([0x04]) + b"\0" * 60))
    h.write(lc.frame(0x0E, bytes([0, 0, 0, 0, 0, 0])))


def main():
    errs = validate()
    if errs:
        sys.exit("图标校验失败: %s" % errs)
    cmd = sys.argv[1] if len(sys.argv) > 1 else "list"
    cfg = load_config()
    bmap = cfg["map"]
    bright_default = int(cfg.get("brightness", 96))

    if cmd == "list":
        print("配置: %s" % CFG_PATH)
        print("状态映射 (状态 -> 图标/颜色/亮度):")
        for st, ent in bmap.items():
            mark = ICONS.get(ent.get("icon") or "", None)
            print("  %-8s -> %-6s %-8s %3d%%" %
                  (st, ent.get("icon") or "(纯色)", ent["color"], ent.get("bright", bright_default)))
            if mark:
                print(ascii_preview(mark))
        return

    found = probe_all()
    print("== 板型握手 ==")
    for h, tail, board_id, ok in found:
        print("  %s -> %s%s" % (tail, board_id, " (STREAM ✓)" if ok else ""))
    tgt, notes = pick_target(found, cfg)
    for n in notes:
        print(n)

    if tgt is None:
        print("\n未找到 square_8_8 (FW>=2.1-STREAM) 目标板, 图标无法显示.")
        sys.exit(1)

    if cmd == "show":
        st = (sys.argv[2] if len(sys.argv) > 2 else "").lower()
        if st not in bmap:
            sys.exit("未知状态: %r. 可用: %s" % (st, ", ".join(bmap)))
        dur = float(sys.argv[3] if len(sys.argv) > 3 else 5.0)
        ent = bmap[st]
        print("\nshow %s: icon=%s color=%s bright=%d%%, %.0fs" %
              (st, ent.get("icon") or "(纯色)", ent["color"], ent.get("bright", bright_default), dur))
        t0 = time.perf_counter()
        while time.perf_counter() - t0 < dur:
            send_state(tgt, st, ent, bright_default)
            time.sleep(0.2)
        off_all(tgt)
        print("done (已全灭+模式复位)")
    elif cmd == "cycle":
        per = float(sys.argv[2] if len(sys.argv) > 2 else 1.0)
        loops = int(sys.argv[3] if len(sys.argv) > 3 else 0)
        states = [s for s in bmap if bmap[s].get("icon")]
        print("\ncycle: %d 个状态图标轮播, %.1fs/个, 轮数=%s" % (len(states), per, loops or "∞"))
        turn, sent, t0 = 0, 0, time.perf_counter()
        try:
            while True:
                for st in states:
                    ent = bmap[st]
                    t_end = time.perf_counter() + per
                    while time.perf_counter() < t_end:
                        send_state(tgt, st, ent, bright_default)
                        sent += 1
                        time.sleep(0.2)
                turn += 1
                if loops and turn >= loops:
                    break
        except KeyboardInterrupt:
            pass
        finally:
            off_all(tgt)
        el = time.perf_counter() - t0
        print("cycle done: %d 轮 / %d 帧发送 / %.1fs" % (turn, sent, el))
    else:
        sys.exit("用法: list | show <状态> [秒] | cycle [秒/图标] [轮数]")

    # 顺手关闭其余打开的设备句柄
    for h, tail, board_id, ok in found:
        try:
            if h:
                h.close()
        except Exception:
            pass


if __name__ == "__main__":
    main()

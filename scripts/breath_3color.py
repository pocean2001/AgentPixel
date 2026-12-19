#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""三色呼吸灯循环: 红 3s -> 蓝 3s -> 绿 3s -> 循环.

每个颜色一个完整呼吸周期(sin: 灭 -> 最亮 -> 灭). 颜色按语义写,
G/B 接线对调由 led_control 的 rgbw_4pwm 板级映射处理.

用法: python breath_3color.py [每段秒数=3] [帧率=50]
Ctrl+C 退出并灭灯.
"""
import os
import sys
import time
import math

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from led_control import Channel, resolve_board

# 颜色语义 (r,g,b) - 蓝/绿按用户看得见的颜色写, 不被固件通道号困扰
SEQUENCE = [
    ("红", (255, 0, 0)),
    ("蓝", (0, 0, 255)),
    ("绿", (0, 255, 0)),
]


def main():
    period = float(sys.argv[1]) if len(sys.argv) > 1 else 3.0
    fps = int(sys.argv[2]) if len(sys.argv) > 2 else 50
    board_name, board = resolve_board("rgbw_4pwm")
    ch = Channel("auto", remap_gb=board.get("color_remap_gb", False))
    frame_dt = 1.0 / fps
    print("三色呼吸: 红%.0fs -> 蓝%.0fs -> 绿%.0fs, %dfps, Ctrl+C 停止"
          % (period, period, period, fps), flush=True)
    try:
        while True:
            for name, rgb in SEQUENCE:
                print("[%s] 呼吸 %.1fs" % (name, period), flush=True)
                t0 = time.monotonic()
                while True:
                    t = time.monotonic() - t0
                    if t >= period:
                        break
                    # sin 呼吸: 0 -> 255 -> 0, 周期 = period
                    level = int(255.0 * (1.0 - math.cos(2.0 * math.pi * t / period)) / 2.0)
                    ch.rgbw((rgb[0] * level) // 255,
                            (rgb[1] * level) // 255,
                            (rgb[2] * level) // 255,
                            0, 255)
                    time.sleep(frame_dt)
    except KeyboardInterrupt:
        pass
    except Exception as e:
        print("ERR: %s" % e, flush=True)
    finally:
        try:
            ch.rgbw(0, 0, 0, 0, 255)   # DATA=0 灭灯
        except Exception:
            pass
        print("已停止并灭灯", flush=True)


if __name__ == "__main__":
    main()

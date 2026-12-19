#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""状态灯 8x8 图标集: 定义源 + 点阵文件生成器 + 预览

状态 -> 图标 (媒体控制语义):
  running  ▶  箭头      静态, STREAM 直刷(不占帧槽)
  busy     ◐  转圈      4 帧动画, PATTERN 帧槽 0-3, 固件自主连播
  paused   ‖  双杠      静态
  stopped  ▢  方框      静态
  waiting  ⋯  流动点    2 帧动画, 帧槽 4-5
  idle     ○  圆环脉冲  2 帧动画, 帧槽 6-7
  offline  ✕  叉        静态

动画图标用固件 PATTERN 自定义帧池(共 8 帧, 本集恰好用满 0-7);
静态图标走 STREAM(0x14) RGB24 直刷, 与帧槽互不干扰。

用法:
  python status_icons.py show           # ASCII 预览全部图标
  python status_icons.py show busy      # 预览单个
  python status_icons.py pack [目录]    # 生成 .txt 点阵文件(默认 references/icons)
  python status_icons.py map            # 打印 status_map.json 的图标映射片段
"""
import os
import sys

# '.'=灭 'X'=主色 (parse_grid: 'X' 不在调色板 -> 默认 MAIN)
ICONS = {
    "running": {
        "alias": ("arrow", "play"),
        "animated": False, "color": "CYAN", "bright": 96, "interval": 0,
        "frames": [[
            "X.......",
            "XX......",
            "XXX.....",
            "XXXX....",
            "XXX.....",
            "XX......",
            "X.......",
            "........",
        ]],
        "desc": "运行 ▶ 箭头",
    },
    "busy": {
        "alias": ("spinner", "work"),
        "animated": True, "color": "YELLOW", "bright": 96, "interval": 4,
        "frames": [
            [  # 上边
                "........",
                "..XXXX..",
                "........",
                "........",
                "........",
                "........",
                "........",
                "........",
            ],
            [  # 右边
                "........",
                "........",
                ".....X..",
                ".....X..",
                ".....X..",
                ".....X..",
                "........",
                "........",
            ],
            [  # 下边
                "........",
                "........",
                "........",
                "........",
                "........",
                "........",
                "..XXXX..",
                "........",
            ],
            [  # 左边
                "........",
                "........",
                ".X......",
                ".X......",
                ".X......",
                ".X......",
                "........",
                "........",
            ],
        ],
        "desc": "忙碌 ◐ 转圈(顺时针 4 帧)",
    },
    "paused": {
        "alias": ("pause",),
        "animated": False, "color": "ORANGE", "bright": 96, "interval": 0,
        "frames": [[
            "........",
            ".XX..XX.",
            ".XX..XX.",
            ".XX..XX.",
            ".XX..XX.",
            ".XX..XX.",
            ".XX..XX.",
            "........",
        ]],
        "desc": "暂停 ‖ 双杠",
    },
    "stopped": {
        "alias": ("stop", "box"),
        "animated": False, "color": "RED", "bright": 96, "interval": 0,
        "frames": [[
            "........",
            ".XXXXXX.",
            ".X....X.",
            ".X....X.",
            ".X....X.",
            ".X....X.",
            ".XXXXXX.",
            "........",
        ]],
        "desc": "停止 ▢ 方框",
    },
    "waiting": {
        "alias": ("dots",),
        "animated": True, "color": "CYAN", "bright": 96, "interval": 25,
        "frames": [
            [
                "........",
                "........",
                "........",
                "........",
                ".X.X.X..",
                "........",
                "........",
                "........",
            ],
            [
                "........",
                "........",
                "........",
                "........",
                "..X.X.X.",
                "........",
                "........",
                "........",
            ],
        ],
        "desc": "等待 ⋯ 流动点(2 帧)",
    },
    "idle": {
        "alias": ("ring", "breath_icon"),
        "animated": True, "color": "GREEN", "bright": 96, "interval": 20,
        "frames": [
            [  # 大环
                "........",
                ".XXXXXX.",
                ".X....X.",
                ".X....X.",
                ".X....X.",
                ".X....X.",
                ".XXXXXX.",
                "........",
            ],
            [  # 小环
                "........",
                "........",
                "..XXXX..",
                "..X..X..",
                "..X..X..",
                "..XXXX..",
                "........",
                "........",
            ],
        ],
        "desc": "空闲 ○ 圆环脉冲(2 帧)",
    },
    "offline": {
        "alias": ("off_icon", "x"),
        "animated": False, "color": "RED", "bright": 96, "interval": 0,
        "frames": [[
            "X......X",
            ".X....X.",
            "..X..X..",
            "...XX...",
            "...XX...",
            "..X..X..",
            ".X....X.",
            "X......X",
        ]],
        "desc": "离线 ✕ 叉",
    },
}

# 帧槽分配(固件 PATTERN 自定义帧池 0..7): busy 0-3, waiting 4-5, idle 6-7
SLOT_BASE = {"busy": 0, "waiting": 4, "idle": 6}
FRAME_LIMIT = 8


def resolve(name):
    """名字/别名 -> 规范图标名."""
    key = (name or "").strip().lower()
    for k, it in ICONS.items():
        if key == k or key in it["alias"]:
            return k
    raise KeyError(name)


def cells_of(rows):
    """8 行字符串 -> 64 个调色板索引 ('.'=0, 其它=1/MAIN)."""
    assert len(rows) == 8 and all(len(r) == 8 for r in rows), rows
    return [0 if c == "." else 1 for row in rows for c in row]


def icon_frames(name):
    """-> (帧列表[64索引], 动画?, 元信息dict). 名字支持别名."""
    key = resolve(name)
    it = ICONS[key]
    return [cells_of(f) for f in it["frames"]], it["animated"], it


def rgb24_frame(cells, color):
    """64 索引 + (r,g,b) -> STREAM enc=1 的 RGB24 缓冲(192B)."""
    r, g, b = color
    out = []
    for v in cells:
        out += [r, g, b] if v else [0, 0, 0]
    return out


def ascii_preview(name):
    key = resolve(name)
    it = ICONS[key]
    n = len(it["frames"])
    head = "%-8s %s  (%s, %d 帧%s)" % (
        key, it["desc"], "动画 interval=%d*10ms" % it["interval"] if it["animated"] else "静态",
        n, ", 帧槽%d-%d" % (SLOT_BASE[key], SLOT_BASE[key] + n - 1) if it["animated"] else "")
    lines = [head]
    for fi, fr in enumerate(it["frames"]):
        lines.append("  帧%d:" % fi if n > 1 else "  帧:")
        lines += ["    |%s|" % r for r in fr]
    return "\n".join(lines)


def write_grid_files(outdir):
    """把全部图标帧生成为 .txt 点阵文件(与 draw/load/scroll 命令兼容)."""
    os.makedirs(outdir, exist_ok=True)
    written = []
    for key, it in ICONS.items():
        base = SLOT_BASE.get(key)
        for fi, fr in enumerate(it["frames"]):
            fn = os.path.join(outdir, "%s_f%d.txt" % (key, fi) if len(it["frames"]) > 1
                              else "%s.txt" % key)
            with open(fn, "w", encoding="utf-8") as f:
                f.write("# %s 帧%d  主色=%s  帧槽=%s\n" % (
                    key, fi, it["color"],
                    (base + fi) if base is not None else "STREAM直刷"))
                f.write("\n".join(fr) + "\n")
            written.append(os.path.basename(fn))
    return written


def map_snippet():
    """打印 status_map.json 可用的图标映射 JSON 片段(仅 8x8 板)."""
    import json
    m = {k: "icon %s %s" % (k, it["color"]) for k, it in ICONS.items()}
    return json.dumps(m, ensure_ascii=False, indent=2)


def main():
    argv = sys.argv[1:]
    cmd = argv[0] if argv else "show"
    if cmd == "show":
        if len(argv) > 1:
            try:
                print(ascii_preview(argv[1]))
            except KeyError:
                sys.exit("未知图标: %s (可用: %s)" % (argv[1], " ".join(ICONS)))
        else:
            print("\n\n".join(ascii_preview(k) for k in ICONS))
    elif cmd == "pack":
        outdir = argv[1] if len(argv) > 1 else os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            "references", "icons")
        files = write_grid_files(outdir)
        print("已生成 %d 个点阵文件 -> %s" % (len(files), outdir))
        for f in files:
            print("  " + f)
    elif cmd == "map":
        print(map_snippet())
    elif cmd == "list":
        for k, it in ICONS.items():
            print("%-8s %-12s 颜色=%-7s %s" % (k, it["alias"] + ("(别名)",), it["color"], it["desc"]))
    else:
        sys.exit("用法: status_icons.py show [名] | pack [目录] | map | list")


if __name__ == "__main__":
    main()

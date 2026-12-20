# -*- coding: utf-8 -*-
"""AgentPixel 灯板统一控制 CLI.

控制 AgentPixel 固件 (VID:PID=0C21:0130, 8x8=64 颗 WS2812):
  - 双通道: HID(VibeKey 64B 帧) 与 CDC(AT 指令); 默认 auto 自动选择
    (HID 优先, 找不到退化 CDC)
  - 模式控制: OFF/SINGLE/CHASE/BREATH/AUTO/PIXELS/RAINBOW/COLOR_WIPE/SCAN/PATTERN
  - 内置图案: HEART/ARROW/STAR/RING/DIAMOND/SMILE/WAVE/CHECKER (槽位 1..8)
  - 写字母/画图形: 8x8 点阵经 PATTERN_LOAD(0x12) 写入自定义帧槽位 0 并显示
  - 创作模式: 任意 8x8 点阵 + 颜色 + 亮度 + 帧动画参数

依赖: pip install hidapi pyserial
用法示例见 SKILL.md; 完整点阵字库见 references/patterns.md
"""
import os
import sys
import time

VID, PID = 0x0C21, 0x0130

# 模式编号 (与固件 config.h 一致)
MODES = {
    "OFF": 0, "SINGLE": 1, "CHASE": 2, "BREATH": 3, "AUTO": 4,
    "PIXELS": 5, "RAINBOW": 6, "COLOR_WIPE": 7, "SCAN": 8, "PATTERN": 9,
    "RAMP": 10,
}
# 固件自主动画模式 (0x17 SET_FX / AT+FX), 仅 rgbw_4pwm 板
FX_MODES = {
    "STATIC": 16, "BLINK": 17, "BREATH": 18, "HUEBREATH": 19,
    "STROBE": 20, "HEARTBEAT": 21, "CROSSFADE": 22, "HUECYCLE": 23,
}
# 内置图案槽位 (固件固定 1..8)
SHAPES = {
    "HEART": 1, "ARROW": 2, "STAR": 3, "RING": 4,
    "DIAMOND": 5, "SMILE": 6, "WAVE": 7, "CHECKER": 8,
}
# 调色板索引 (PATTERN 自定义帧每格取值 0..15)
PALETTE = {
    "OFF": 0, "MAIN": 1, "RED": 2, "GREEN": 3, "BLUE": 4,
    "YELLOW": 5, "CYAN": 6, "MAGENTA": 7, "WHITE": 8,
    "ORANGE": 9, "PURPLE": 10, "PINK": 11,
}
# 常用颜色 RGB (主色, 用于 SET_LED / 单色模式)
COLORS = {
    "RED": (255, 0, 0), "GREEN": (0, 255, 0), "BLUE": (0, 0, 255),
    "YELLOW": (255, 255, 0), "CYAN": (0, 255, 255), "MAGENTA": (255, 0, 255),
    "WHITE": (255, 255, 255), "ORANGE": (255, 165, 0), "PURPLE": (128, 0, 255),
    "PINK": (255, 105, 180), "GOLD": (255, 215, 0), "LIME": (180, 255, 0),
}
# 8x8 内置图形点阵 (1=亮), 与固件内置形状对应, 供 scroll/random 作滚动源
GRAPHICS = {
    "HEART":   ["00100100", "01111110", "11111111", "11111111",
                "01111110", "00111100", "00011000", "00000000"],
    "ARROW":   ["00011000", "00111100", "01111110", "00011000",
                "00011000", "00011000", "00011000", "00000000"],
    "STAR":    ["00011000", "00011000", "11111111", "01111110",
                "00111100", "01111110", "11011011", "00000000"],
    "RING":    ["00111100", "01100110", "11000011", "11000011",
                "11000011", "11000011", "01100110", "00111100"],
    "DIAMOND": ["00011000", "00111100", "01111110", "11111111",
                "11111111", "01111110", "00111100", "00011000"],
    "SMILE":   ["00111100", "01000010", "10100101", "10000001",
                "10100101", "10011001", "01000010", "00111100"],
    "WAVE":    ["00000000", "01100110", "11011011", "00000000",
                "00000000", "01100110", "11011011", "00000000"],
    "CHECKER": ["10101010", "01010101", "10101010", "01010101",
                "10101010", "01010101", "10101010", "01010101"],
}
SCROLL_DIRS = ("up", "down", "left", "right")

# 板级定义: 不同物理灯板的颗数/布局/可用模式与命令。
#   layout:  "grid8x8"=8x8 阵列; "line"=单列/单排灯带
#   chase:   "perimeter"=四边绕圈(仅 8x8); "linear"=沿灯带线形跑马
#   denied_*: 该板不支持的命令/模式 (空=全支持)
BOARDS = {
    "square_8_8": {
        "pixels": 64, "layout": "grid8x8", "chase": "perimeter",
        "label": "8x8 阵列灯",
        "denied_commands": (), "denied_modes": (),
    },
    "singlerow_18": {
        "pixels": 18, "layout": "line", "chase": "linear",
        "label": "单列 18 颗灯",
        # 这些命令/模式依赖 8x8 点阵帧缓冲, 单列灯带上显示不出来
        "denied_commands": ("shape", "char", "draw", "load", "frame", "scroll"),
        "denied_modes": ("PATTERN",),
    },
    "rgbw_4pwm": {
        "pixels": 4, "layout": "rgbw4", "chase": "linear",
        "label": "4路PWM RGBW 灯",
        # 4 路硬件 PWM 直驱 R/G/B/W, 没有 8x8 点阵缓冲, 也没有逐像素概念
        "denied_commands": ("shape", "char", "draw", "load", "frame", "scroll",
                            "stream", "stream_scroll", "rainbow"),
        "denied_modes": ("PATTERN", "PIXELS", "COLOR_WIPE", "SCAN"),
        # 用户板接线: 固件 G 通道实际接蓝灯, B 通道实际接绿灯 (2026-12-19 实测)
        # 顶层按颜色语义下发时, 在应用层把 G/B 对调再发给固件, 使"绿色"命令真的亮绿灯
        "color_remap_gb": True,
        # 支持固件自主动画 (HID 0x17 SET_FX / CDC AT+FX) 与 4 路直驱命令
        "fx_capable": True,
    },
    # 2026-12-19 用户指定: 当前这块 4PWM 板的正式板级名 (硬件与 rgbw_4pwm 完全相同).
    # "double_rgb" = 两组 RGB 语义通道的称呼; 固件仍是 R/G/B/W 四路 PWM.
    "double_rgb": {
        "pixels": 4, "layout": "rgbw4", "chase": "linear",
        "label": "双 RGB / 4路PWM 灯",
        "denied_commands": ("shape", "char", "draw", "load", "frame", "scroll",
                            "stream", "stream_scroll", "rainbow"),
        "denied_modes": ("PATTERN", "PIXELS", "COLOR_WIPE", "SCAN"),
        "color_remap_gb": True,
        "fx_capable": True,
    },
}
BOARD_ALIASES = {
    "squre_8_8": "square_8_8", "square8x8": "square_8_8", "8x8": "square_8_8",
    "single18": "singlerow_18", "singlerow": "singlerow_18", "line18": "singlerow_18",
    "4pwm": "rgbw_4pwm", "rgbw": "rgbw_4pwm", "rgbw4": "rgbw_4pwm",
    "doublergb": "double_rgb", "double-rgb": "double_rgb", "drgb": "double_rgb",
}
DEFAULT_BOARD = "square_8_8"


def resolve_board(name):
    """返回 (规范化板级名, 定义 dict)。未知板级报错退出。"""
    key = (name or DEFAULT_BOARD).lower().strip().replace("-", "_")
    key = BOARD_ALIASES.get(key, key)
    if key not in BOARDS:
        sys.exit("未知板级: %s. 可用: %s" % (name, ", ".join(BOARDS)))
    return key, BOARDS[key]


def check_board(board_name, board, cmd, args):
    """按板级定义拦截不适用的命令/模式。"""
    if cmd in board["denied_commands"]:
        sys.exit("板级 %s(%s) 不支持命令 %s —— 该命令依赖 8x8 点阵帧缓冲" %
                 (board_name, board["label"], cmd))
    if cmd == "mode" and args:
        mode = args[0].upper()
        if mode in board["denied_modes"]:
            sys.exit("板级 %s(%s) 不支持模式 %s —— 该模式是 8x8 图案显示" %
                     (board_name, board["label"], mode))


def list_boards():
    print("可用板级定义 (--board <名称>, 选板后自动带入颗数/布局/跑马方式):")
    for name, b in BOARDS.items():
        print("  %-14s %-14s 颗数=%-3d 布局=%-8s 跑马=%s" %
              (name, b["label"], b["pixels"], b["layout"], b["chase"]))
        if b["denied_commands"]:
            print("      禁用命令: %s" % ", ".join(b["denied_commands"]))
        if b["denied_modes"]:
            print("      禁用模式: %s" % ", ".join(b["denied_modes"]))


def check_board(board, cmd, args):
    """按板级定义拦截不适用的命令/模式; 通过则静默返回。"""
    if cmd in board["denied_commands"]:
        sys.exit("板级 %s 不支持命令 '%s' —— 该命令依赖 8x8 点阵帧.\n"
                 "该板可用: info/mode/rainbow/rainbow_breath/off"
                 % (board["label"], cmd))
    if cmd == "mode" and args:
        m = args[0].upper()
        if m in board["denied_modes"]:
            sys.exit("板级 %s 不支持模式 %s —— 请改用 SINGLE/CHASE/BREATH/RAINBOW 等线性模式"
                     % (board["label"], m))


def _import_hid(quiet=False):
    try:
        import hid
        return hid
    except ImportError:
        if quiet:
            return None
        sys.exit("需要 hidapi: pip install hidapi")


def _import_serial(quiet=False):
    try:
        import serial
        from serial.tools import list_ports
        return serial, list_ports
    except ImportError:
        if quiet:
            return None
        sys.exit("需要 pyserial: pip install pyserial")


def _find_cdc_ports():
    """枚举 dongle CDC 串口 (VID:PID 匹配). pyserial 缺失返回空表."""
    m = _import_serial(quiet=True)
    if not m:
        return []
    serial, list_ports = m
    return [p.device for p in list_ports.comports()
            if p.vid == VID and p.pid == PID]


def frame(cmd, payload=()):
    """构造 64B VibeKey 帧: 0x55 + cmd + payload + XOR[1..62]."""
    f = bytearray(64)
    f[0] = 0x55
    f[1] = cmd
    for i, b in enumerate(payload):
        f[2 + i] = b & 0xFF
    x = 0
    for b in f[1:63]:
        x ^= b
    f[63] = x
    return bytes(f)


class Channel:
    """统一通道: channel='hid' 走 VibeKey 帧, 'cdc' 走 AT 指令,
    'auto'(默认) 先试 HID, 找不到退化 CDC——灯板双通道, AT 路径支持
    info/mode/shape/frame/rainbow/rainbow_breath/off; 写帧类(char/draw/
    scroll/load)仅 HID, CDC 上会明确报错。"""

    def __init__(self, channel="auto", remap_gb=False):
        # remap_gb=True: 顶层颜色语义 G<->B 对调后再下发 (用户板 G通道=蓝/B通道=绿)
        self.remap_gb = bool(remap_gb)
        req = (channel or "auto").lower()
        if req in ("hid", "auto"):
            if self._open_hid():
                self.channel = "hid"
                return
            if req == "hid":
                sys.exit("未找到 HID 设备 (VID:PID=%04X:%04X)" % (VID, PID))
        if req in ("cdc", "auto"):
            if self._open_cdc():
                self.channel = "cdc"
                return
            if req == "cdc":
                sys.exit("未找到 CDC 串口 (VID:PID=%04X:%04X)" % (VID, PID))
        sys.exit("未找到设备 (VID:PID=%04X:%04X): HID 与 CDC 串口均不可用"
                 % (VID, PID))

    def _open_hid(self):
        hid = _import_hid(quiet=True)
        if not hid:
            return False
        devs = [d for d in hid.enumerate(VID, PID)
                if d.get("interface_number") == 0]
        if not devs:
            return False
        self.h = hid.device()
        self.h.open_path(devs[0]["path"])
        self.h.set_nonblocking(True)
        return True

    def _open_cdc(self):
        ports = _find_cdc_ports()
        if not ports:
            return False
        serial, _lp = _import_serial()
        self.s = serial.Serial(ports[0], 115200, timeout=0.05)
        self.port = ports[0]
        return True

    def _drain(self, sec):
        buf = b""
        t = time.time()
        while time.time() - t < sec:
            if self.s.in_waiting:
                buf += self.s.read(self.s.in_waiting)
            time.sleep(0.005)
        return buf

    def _flush_hid(self):
        t = time.time()
        while time.time() - t < 0.2:
            try:
                if not self.h.read(64, 30):
                    break
            except OSError:
                pass

    def _at(self, cmd, timeout=0.25):
        self.s.reset_input_buffer()
        self.s.write((cmd + "\r\n").encode())
        return self._drain(timeout).decode("utf-8", "replace")

    def _hid_cmd(self, cmd, payload=(), timeout=0.5):
        self.h.write(frame(cmd, payload))
        t = time.time()
        while time.time() - t < timeout:
            try:
                r = self.h.read(64, 80)
            except OSError:
                continue
            if r and r[0] == 0x55:
                return r
        return None

    def _hid_version(self):
        """从 HID INFO 帧解析固件版本/能力/板型. v1.1+ 布局:
        [9]=major [10]=minor [13]=caps [14]=rev [15..18]='4PWM' [19]=通道数.
        老固件 [9]=1 [10..12]='VK1' -> 检测 ASCII 'V' 判为 unknown. """
        r = self._hid_cmd(0x0B)
        if not r or r[0] != 0x55:
            return None
        major, minor, caps, rev = r[9], r[10], r[13], r[14]
        board = bytes(r[15:19]).decode("ascii", "replace").strip("\x00")
        if r[10] == ord('V'):     # 老版 [10..12]="VK1", 无版本字段
            return dict(ver="?.?", major=0, minor=0, caps=r[13], board="legacy",
                        ch=r[19], legacy=True)
        return dict(ver="%d.%d" % (major, minor), major=major, minor=minor,
                    caps=caps, board=board, ch=r[19], rev=rev)

    def version(self):
        """读固件版本: CDC 走 AT+VER, HID 走 INFO 帧, 返回统一字符串."""
        if self.channel == "cdc":
            return self._at("AT+VER").strip()
        v = self._hid_version()
        if not v:
            return "VER 无应答"
        if v.get("legacy"):
            return ("FW=unknown (legacy VibeKey, 无版本字段) CAPS=%02X CH=%d "
                    "— 需烧录 v1.1+ 固件才支持 FX" % (v["caps"], v["ch"]))
        fx = "FX" if (v["caps"] & 0x01) else "noFX"
        return ("FW=%s CAPS=%02X BOARD=%s CH=%d %s" %
                (v["ver"], v["caps"], v["board"], v["ch"], fx))

    def info(self):
        # 完整状态(MODE/PARAM/BRIGHT)只在 CDC AT+INFO 里; HID INFO 是 VibeKey
        # 标准布局, 无这些字段. 故优先开 CDC 读完整状态, 失败退回 HID 有限字段.
        if self.channel == "cdc":
            return self._at("AT+INFO").strip()
        serial, list_ports = _import_serial()
        ports = [p.device for p in list_ports.comports()
                 if p.vid == VID and p.pid == PID]
        for port in ports:
            try:
                s = serial.Serial(port, 115200, timeout=0.05)
                s.reset_input_buffer()
                s.write(b"AT+INFO\r\n")
                buf = b""
                t = time.time()
                while time.time() - t < 0.3:
                    if s.in_waiting:
                        buf += s.read(s.in_waiting)
                    time.sleep(0.005)
                s.close()
                txt = buf.decode("utf-8", "replace").strip()
                if "MODE=" in txt:
                    return txt
            except Exception:
                pass
        # CDC 不可用 -> 退回 HID 帧能提供的字段(pixels/channel/caps)
        r = self._hid_cmd(0x0B)
        if not r:
            return "INFO 无应答"
        v = self._hid_version()
        if v and v["major"]:
            return ("FW=%s CAPS=%02X BOARD=%s CH=%d "
                    "(MODE/BRIGHT 需 CDC 通道读)" %
                    (v["ver"], v["caps"], v["board"], v["ch"]))
        return ("FW_VIA_HID=? PIXELS=%d CH=%d CAPS=0x%02X "
                "(MODE/BRIGHT 需 CDC 通道读)" %
                (r[17] | (r[18] << 8), r[19], r[13]))

    def strip(self, pixels=64, bright=96):
        if self.channel == "cdc":
            return self._at("AT+STRIP=%d,%d" % (pixels, bright)).strip()
        r = self._hid_cmd(0x10, [pixels & 0xFF, pixels >> 8, bright])
        return "ACK status=%d" % (r[2] if r else -1)

    def _color_map(self, rgb):
        """按板级接线重映射颜色 (r,g,b) -> 固件 (r,g,b). 仅 rgbw_4pwm 需要 G/B 对调."""
        r, g, b = rgb
        return (r, b, g) if self.remap_gb else (r, g, b)

    def rgbw(self, r8, g8, b8, w8, bright):
        """直接设 4 路 R/G/B/W 占空比. 仅 rgbw_4pwm 板支持 (HID 0x15 / CDC AT+RGBW)."""
        r8, g8, b8 = self._color_map((r8, g8, b8))
        if self.channel == "cdc":
            return self._at("AT+RGBW=%d,%d,%d,%d,%d" %
                            (r8, g8, b8, w8, bright)).strip()
        r = self._hid_cmd(0x15, [r8, g8, b8, w8, bright])
        return "ACK status=%d" % (r[2] if r else -1)

    def set_fx(self, mode, speed, hue, bright, rgbw, rgb2=(0, 0, 0)):
        """固件自主动画 (HID 0x17 / CDC AT+FX): 发一次即由固件 Tick 推进。
        rgbw=(r,g,b,w) 语义颜色, G/B 由 _color_map 转换到固件通道。"""
        r, g, b, w = rgbw
        r, g, b = self._color_map((r, g, b))
        r2, g2, b2 = self._color_map(rgb2)
        if self.channel == "cdc":
            return self._at("AT+FX=%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d" %
                            (mode, speed, hue, bright, r, g, b, w, r2, g2, b2)).strip()
        pay = [mode, speed, hue, bright, r, g, b, w, r2, g2, b2]
        resp = self._hid_cmd(0x17, pay)
        return "ACK status=%d" % (resp[2] if resp else -1)

    def single_channel(self, ch, level, bright):
        """单独设一路 ch:0=R 1=G 2=B 3=W (HID 0x16 / CDC AT+CH)."""
        if self.remap_gb and ch in (1, 2):
            ch = 3 - ch          # 1(G)<->2(B)
        if self.channel == "cdc":
            return self._at("AT+CH=%d,%d,%d" % (ch, level, bright)).strip()
        r = self._hid_cmd(0x16, [ch, level, bright])
        return "ACK status=%d" % (r[2] if r else -1)

    def led(self, mode, param, bright, rgb):
        """设置灯效. mode int, param int, bright 0..255, rgb=(r,g,b)."""
        r_, g_, b_ = self._color_map(rgb)
        if self.channel == "cdc":
            return self._at("AT+LED=%d,%d,%d,%d,%d,%d" %
                            (mode, param, bright, r_, g_, b_)).strip()
        r = self._hid_cmd(0x0E, [mode, param, bright, r_, g_, b_])
        return "ACK status=%d" % (r[2] if r else -1)

    def pattern_load(self, slot, cells):
        """写 8x8 点阵 (64 个调色板索引) 到固件帧槽位. 仅 HID 支持."""
        if self.channel != "hid":
            return "ERR: 自定义帧写入(0x12)仅 HID 通道支持, 请用 --channel hid"
        if len(cells) != 64:
            return "ERR: 需要 64 个索引, 实际 %d" % len(cells)
        for half in (0, 1):
            r = self._hid_cmd(0x12, [slot, half] + list(cells[half * 32:(half + 1) * 32]))
            if not r or r[1] != 0x06 or r[2] != 0:
                return "ERR: PATTERN_LOAD 第%d包失败" % (half + 1)
        return "OK: 帧槽位 %d 已写入" % slot

    def pattern_cfg(self, slot, frames, interval, reverse, color):
        """配置 PATTERN 播放 (固件 0x13). slot=0 自定义帧, frames=1..8,
        interval=帧间隔*10ms, reverse=0/1, color=(r,g,b) 全0则沿用主色.
        CDC 用 AT+PATTERN, HID 用 0x13 帧.
        """
        r_, g_, b_ = color
        if self.channel == "cdc":
            # AT+PATTERN=<slot>,<frames>,<int10ms>,<flags>,<r>,<g>,<b>
            return self._at("AT+PATTERN=%d,%d,%d,%d,%d,%d,%d" %
                            (slot, frames, interval, 1 if reverse else 0,
                             r_, g_, b_)).strip()
        resp = self._hid_cmd(0x13, [slot, frames, interval,
                                    1 if reverse else 0, r_, g_, b_])
        return "ACK status=%d" % (resp[2] if resp else -1)

    def stream_frame(self, buf, enc=0, ack=False):
        """STREAM(0x14) 发一整帧实时帧流. 仅 HID 支持.
        buf: npx 个调色板索引(enc=0) 或 npx*3 字节 RGB24(enc=1).
        flags: bit0=编码 bit1=帧齐回ACK bit2=帧复位(首包自动带).
        固件帧齐自动 flush 并复位索引; 返回包数, 通道不对返回 -1."""
        if self.channel != "hid":
            return -1
        npkt = 0
        total = len(buf)
        for off in range(0, total, 60):
            fl = (enc | 0x04) if off == 0 else enc
            if ack and off + 60 >= total:
                fl |= 0x02
            chunk = bytes(buf[off:off + 60]).ljust(60, b"\0")
            self.h.write(frame(0x14, bytes([fl]) + chunk))
            npkt += 1
        return npkt

    def stream_probe(self, npx):
        """发一帧带 ACK 的空帧, 验证固件支持 0x14 (需 >= 2.1-STREAM)."""
        if self.channel != "hid":
            return False
        self.stream_frame(bytes(npx), ack=True)
        t = time.time()
        while time.time() - t < 0.4:
            try:
                r = self.h.read(64, 60)
            except OSError:
                continue
            if r and r[0] == 0x55 and r[1] == 0x06:
                return True
        return False

    def off(self):
        if self.channel == "cdc":
            return self._at("AT+OFF").strip()
        self.led(0, 0, 0, (0, 0, 0))
        return "OK"

    def close(self):
        if self.channel == "cdc":
            self.s.close()
        else:
            self.h.close()


def parse_color(value):
    """颜色: 名称(RED/...) 或 0xRRGGBB 或 R,G,B."""
    if value is None:
        return COLORS["WHITE"]
    v = value.upper().strip()
    if v in COLORS:
        return COLORS[v]
    if v.startswith("0X") or v.startswith("#"):
        h = v.lstrip("0X").lstrip("#")
        if len(h) == 6:
            return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))
    parts = v.replace(" ", "").split(",")
    if len(parts) == 3:
        return tuple(int(p) for p in parts)
    sys.exit("无法识别颜色: %s (用 RED 或 0xFF0000 或 255,0,0)" % value)


def parse_grid(lines, palette):
    """把 8 行文本点阵转成 64 索引. 字符: . =灭, 其它查 palette 或默认 MAIN."""
    rows = [ln.strip() for ln in lines if ln.strip() != ""]
    if len(rows) != 8:
        sys.exit("点阵必须 8 行, 实际 %d 行" % len(rows))
    cells = []
    for row in rows:
        if len(row) != 8:
            sys.exit("每行必须 8 个字符: %r" % row)
        for ch in row:
            if ch == ".":
                cells.append(0)
            elif ch.upper() in palette:
                cells.append(palette[ch.upper()])
            else:
                cells.append(1)  # 非 . 字符默认主色
    return cells


def usage():
    print("""AgentPixel 灯板控制 CLI  (VID:PID=0C21:0130, 双通道 HID/CDC)

用法:
  led_control.py boards                        列出板级定义(颗数/布局/禁用项)
  led_control.py info                          读状态
  led_control.py version                       读固件版本/能力(别名 ver)
  led_control.py mode <模式> [颜色] [亮度] [档位]  设置基础模式(BREATH 档位0-5)
  led_control.py shape <形状> [颜色] [亮度]     显示内置图案(1..8)
  led_control.py char <字符> [颜色] [亮度]      显示内置点阵字母/数字(A-Z 0-9)
  led_control.py draw <点阵文件> [亮度]         显示自定义 8x8 点阵(txt, . =灭)
  led_control.py load <点阵文件> <槽位>          写自定义帧到槽位(创作模式)
  led_control.py frame <槽位> [亮度]             显示已写入的帧槽位
  led_control.py fx <模式> [speed] [hue] [bright] [颜色] [颜色2]  固件自主动画(仅 rgbw_4pwm)
      模式: STATIC BLINK BREATH HUEBREATH STROBE HEARTBEAT CROSSFADE HUECYCLE
      speed=周期*20ms(1..255, 3秒=150), hue=换色速度(0停), 颜色=名字或R,G,B[,W]
  led_control.py rgbw <R>,<G>,<B>,<W> [亮度]    直接设 4 路 PWM 占空比(仅 rgbw_4pwm 板)
  led_control.py channel <ch> <级别> [亮度]     设单路: ch=R|G|B|W 或 0..3(仅 rgbw_4pwm 板)
  led_control.py rainbow [--speed 毫秒]         七彩跑马: 单颗灯沿四边绕圈(持续下发)
  led_control.py rainbow_breath                幻彩呼吸(彩虹色+亮度呼吸,持续下发)
  led_control.py scroll <方向> <源> [速度ms] [颜色]  上下/左右翻滚(8帧循环)
  led_control.py stream <效果> [fps] [颜色] [亮度]  实时帧流动画(需固件>=2.1-STREAM)
  led_control.py stream_scroll <源> [fps] [颜色] [left|right]  整帧流滑入滑出滚动
  led_control.py off                           熄灯

手动灯效(非 info/version)会自动暂停 hook 状态灯; 恢复: python status_light.py enable

实时帧流(stream):
  上位机逐帧推整帧, 固件哑渲染, 刷新率完全由主机侧控制(实测64颗可到170fps+).
  效果: slide(亮度波滑动) / comet(彗星跑点) / breath(全局呼吸,感知曲线x^2.2)
  fps 默认 30. 仅 HID 通道. 例: stream comet 60 / stream breath 40 RED

翻滚:
  方向: up down left right
  源:   HEART/ARROW/STAR/RING/DIAMOND/SMILE/WAVE/CHECKER, 或单个字母数字, 或 RANDOM
  速度: 帧间隔毫秒(默认120, 越小越快; 40=快速, 300=慢速); 颜色可填 RANDOM 随机
  例: scroll up STAR 100 CYAN / scroll left A 80 RANDOM / scroll right RANDOM 60

七彩跑马(rainbow):
  用固件 SINGLE 模式(mode=1, param=像素序号)实现, 每步先清屏再亮一颗, 无残影.
  路径由板级定义决定: square_8_8 = 单颗沿 8x8 四边顺时针绕圈(28格);
  singlerow_18 = 沿单列灯带线形来回跑. --duration 0 表示无限循环。

幻彩呼吸(改变颜色 + 下发呼吸灯模式):
  rainbow_breath 下发 BREATH 呼吸灯模式(呼吸由固件平滑计算), 上位机循环
  改变 RGB 颜色实现幻彩. 用 --duration 秒数控制时长(默认8s), Ctrl+C 可提前停。

通用选项(放任意位置):
  --channel hid|cdc|auto  通道, 默认 auto: HID 优先, 找不到退化 CDC(AT 指令)
                          注: 写帧类命令(char/draw/scroll/load)仅 HID 支持
  --bright <0-255>      亮度(也可用位置参数)
  --board <name>        板级定义: square_8_8(默认,8x8阵列) / singlerow_18(单列18颗)
                        选板自动带入颗数/布局/跑马路径, 并屏蔽该板不适用的命令与模式
  --pixels <n>          灯板颗数, 覆盖板级默认值 (1..256)
  --duration <秒>       rainbow / rainbow_breath 运行时长, 默认 8, 0=无限
  --speed <毫秒>        rainbow 跑马每步间隔, 默认 80
  --period <毫秒>       rainbow / rainbow_breath 颜色循环周期, 默认 2600
  --grade <0-5>         rainbow_breath 呼吸档位(固件 3400/2600/1800/1200/4800/6400ms), 默认 1
  --fade <毫秒>         rainbow / rainbow_breath 淡入时长, 默认 600 (切换柔和无闪动)

点阵文件: 8 行 x 8 字符, '.'=灭, '#'/其它=主色, 或数字=调色板索引
颜色: RED/GREEN/BLUE/YELLOW/CYAN/MAGENTA/WHITE/ORANGE/PURPLE/PINK/GOLD/LIME
      或 0xRRGGBB 或 R,G,B  (亮度20% => 51)
模式: OFF SINGLE CHASE BREATH AUTO PIXELS RAINBOW COLOR_WIPE SCAN PATTERN
形状: HEART ARROW STAR RING DIAMOND SMILE WAVE CHECKER
""")


def main():
    argv = sys.argv[1:]
    if not argv or argv[0] in ("-h", "--help", "help"):
        usage()
        return

    channel = "auto"
    bright = None
    board_name = DEFAULT_BOARD
    pixels = None                 # None=取板级默认值; --pixels 显式覆盖
    duration = 8.0
    period = 2600
    speed = 80
    grade = None
    fade_ms = 600
    rest = []
    i = 0
    while i < len(argv):
        a = argv[i]
        if a == "--channel" and i + 1 < len(argv):
            channel = argv[i + 1]; i += 2; continue
        if a == "--board" and i + 1 < len(argv):
            board_name = argv[i + 1]; i += 2; continue
        if a == "--bright" and i + 1 < len(argv):
            bright = int(argv[i + 1]); i += 2; continue
        if a == "--pixels" and i + 1 < len(argv):
            pixels = int(argv[i + 1]); i += 2; continue
        if a == "--duration" and i + 1 < len(argv):
            duration = float(argv[i + 1]); i += 2; continue
        if a == "--period" and i + 1 < len(argv):
            period = int(argv[i + 1]); i += 2; continue
        if a == "--speed" and i + 1 < len(argv):
            speed = int(argv[i + 1]); i += 2; continue
        if a == "--grade" and i + 1 < len(argv):
            grade = int(argv[i + 1]); i += 2; continue
        if a == "--fade" and i + 1 < len(argv):
            fade_ms = int(argv[i + 1]); i += 2; continue
        rest.append(a); i += 1

    if not rest:
        usage()
        return
    cmd = rest[0].lower()
    args = rest[1:]

    # 板级定义: 解析名称 -> 自动带入颗数; 显式 --pixels 优先
    board_name, board = resolve_board(board_name)
    if pixels is None:
        pixels = board["pixels"]

    if cmd == "boards":
        list_boards()
        return

    check_board(board, cmd, args)

    # 手动灯效: 先暂停 hook 状态灯 (命令行直调才生效; status_light 复用 run() 不触发)
    if _MANUAL and cmd in LIGHT_CMDS:
        _pause_status_light()

    ch = Channel(channel, remap_gb=board.get("color_remap_gb", False))
    try:
        if cmd == "info":
            print(ch.info())

        elif cmd in ("version", "ver"):
            print(ch.version())

        elif cmd == "off":
            print(ch.off())

        elif cmd == "mode":
            if not args:
                sys.exit("用法: led_control.py mode <模式> [颜色] [亮度] [档位]")
            name = args[0].upper()
            if name not in MODES:
                sys.exit("未知模式: %s. 可用: %s" % (name, " ".join(MODES)))
            color = parse_color(args[1]) if len(args) > 1 else COLORS["WHITE"]
            b = int(args[2]) if len(args) > 2 else (bright if bright is not None else 96)
            grade = int(args[3]) if len(args) > 3 else 0   # BREATH 档位 0..5 (6400ms 最慢)
            ch.strip(pixels, b)
            print(ch.led(MODES[name], grade, b, color))
            print("已设置模式 %s 颜色%s 亮度%d 档位%d" % (name, color, b, grade))

        elif cmd == "rgbw":
            if not board.get("fx_capable"):
                sys.exit("命令 rgbw 需要 4路PWM 板级 (当前 %s)" % board_name)
            if not args:
                sys.exit("用法: led_control.py rgbw <R>,<G>,<B>,<W> [亮度] --board rgbw_4pwm")
            parts = args[0].split(",")
            if len(parts) != 4:
                sys.exit("需要 4 个通道值 R,G,B,W (0..255)")
            levels = tuple(int(p) for p in parts)
            if any(v < 0 or v > 255 for v in levels):
                sys.exit("通道值须 0..255")
            b = int(args[1]) if len(args) > 1 else (bright if bright is not None else 255)
            print(ch.rgbw(*levels, b))
            print("已设 4 路 PWM: R=%d G=%d B=%d W=%d 亮度=%d" % (levels + (b,)))

        elif cmd == "channel":
            if not board.get("fx_capable"):
                sys.exit("命令 channel 需要 4路PWM 板级 (当前 %s)" % board_name)
            if len(args) < 2:
                sys.exit("用法: led_control.py channel <ch> <级别> [亮度] --board rgbw_4pwm")
            cmap = {"R": 0, "G": 1, "B": 2, "W": 3}
            ckey = args[0].upper()
            ch_idx = cmap[ckey] if ckey in cmap else int(ckey)
            if ch_idx < 0 or ch_idx > 3:
                sys.exit("通道须 R/G/B/W 或 0..3")
            level = int(args[1])
            if level < 0 or level > 255:
                sys.exit("级别须 0..255")
            b = int(args[2]) if len(args) > 2 else (bright if bright is not None else 255)
            print(ch.single_channel(ch_idx, level, b))
            print("已设通道 %s = %d 亮度=%d" % (ckey, level, b))

        elif cmd == "fx":
            # fx <模式> [speed] [hue] [bright] [颜色] [颜色2]
            #   颜色 = 名字(RED/GREEN/...) 或 R,G,B[,W]; 颜色2 仅 CROSSFADE 用
            if not board.get("fx_capable"):
                sys.exit("命令 fx 需要 4路PWM 板级 (当前 %s)" % board_name)
            if not args:
                sys.exit("用法: led_control.py fx <模式> [speed] [hue] [bright] [颜色] [颜色2] --board rgbw_4pwm\n"
                         "  模式: %s\n"
                         "  speed 1..255=周期*10ms, hue 0=不换色, 颜色可用名字或 R,G,B[,W]"
                         % " ".join(FX_MODES))
            fxname = args[0].upper()
            if fxname not in FX_MODES:
                sys.exit("未知 fx 模式: %s. 可用: %s" % (fxname, " ".join(FX_MODES)))
            fxmode = FX_MODES[fxname]
            speed = int(args[1]) if len(args) > 1 else 100
            hue = int(args[2]) if len(args) > 2 else 0
            fx_bright = int(args[3]) if len(args) > 3 else 255
            if not (0 <= speed <= 255 and 0 <= hue <= 255 and 0 <= fx_bright <= 255):
                sys.exit("speed/hue/bright 须 0..255")

            def _parse_rgbw(s, default):
                if s is None:
                    return default
                if s.upper() in COLORS:
                    c = COLORS[s.upper()]
                    return (c[0], c[1], c[2], 0)
                p = tuple(int(x) for x in s.split(","))
                if len(p) == 3:
                    p = (p[0], p[1], p[2], 0)
                if len(p) != 4 or any(v < 0 or v > 255 for v in p):
                    sys.exit("颜色须名字或 R,G,B[,W] (0..255): %s" % s)
                return p

            rgbw = _parse_rgbw(args[4] if len(args) > 4 else None, (255, 0, 0, 0))
            rgb2 = _parse_rgbw(args[5] if len(args) > 5 else None, (0, 0, 255, 0))
            print(ch.set_fx(fxmode, speed, hue, fx_bright, rgbw, rgb2[:3]))
            print("已设 FX %s speed=%d(hue=%d) 亮度=%d 色A=%s 色B=%s" %
                  (fxname, speed, hue, fx_bright, rgbw[:3], rgb2[:3]))

        elif cmd == "shape":
            if not args:
                sys.exit("用法: led_control.py shape <形状> [颜色] [亮度]")
            name = args[0].upper()
            if name not in SHAPES:
                sys.exit("未知形状: %s. 可用: %s" % (name, " ".join(SHAPES)))
            color = parse_color(args[1]) if len(args) > 1 else COLORS["CYAN"]
            b = int(args[2]) if len(args) > 2 else (bright if bright is not None else 96)
            ch.strip(pixels, b)
            print(ch.led(9, SHAPES[name], b, color))
            print("已显示图案 %s 颜色%s 亮度%d" % (name, color, b))

        elif cmd == "rainbow":
            b = bright if bright is not None else 96
            n = rainbow_chase(ch, duration=duration, step_ms=speed,
                              period=period, bright=b, pixels=pixels,
                              fade_ms=fade_ms, chase=board["chase"])
            desc = ("单颗沿四边绕圈" if board["chase"] == "perimeter"
                    else "单颗沿灯带线形跑")
            print("七彩跑马结束: %d 步 (%s, %s, %d颗)" %
                  (n, desc, board_name, pixels))

        elif cmd == "rainbow_breath":
            b = bright if bright is not None else 200
            n = rainbow_breath(ch, duration=duration, period=period,
                               bright=b, grade=grade, fade_ms=fade_ms)
            print("幻彩呼吸结束: 下发 %d 次颜色 (BREATH 模式, 固件自主呼吸)" % n)

        elif cmd == "char":
            if not args:
                sys.exit("用法: led_control.py char <字符> [颜色] [亮度]")
            letter = args[0].upper()
            glyph = FONT5x7.get(letter)
            if not glyph:
                sys.exit("字库无此字符: %s. 见 references/patterns.md 或自定义 draw" % letter)
            color = parse_color(args[1]) if len(args) > 1 else COLORS["WHITE"]
            b = int(args[2]) if len(args) > 2 else (bright if bright is not None else 96)
            cells = font_to_grid(glyph)
            ch.strip(pixels, b)
            r = ch.pattern_load(0, cells)
            print(r)
            if r.startswith("ERR"):
                sys.exit("字模写入失败, 未显示字符")
            print(ch.led(9, 0, b, color))
            print("已显示字符 %s 颜色%s 亮度%d" % (letter, color, b))

        elif cmd == "draw":
            if not args:
                sys.exit("用法: led_control.py draw <点阵文件> [亮度]")
            cells = load_grid_file(args[0])
            b = int(args[1]) if len(args) > 1 else (bright if bright is not None else 96)
            ch.strip(pixels, b)
            r = ch.pattern_load(0, cells)
            print(r)
            if r.startswith("ERR"):
                sys.exit("字模写入失败, 未显示点阵")
            print(ch.led(9, 0, b, COLORS["WHITE"]))
            print("已显示自定义点阵 %s 亮度%d" % (args[0], b))

        elif cmd == "load":
            if len(args) < 2:
                sys.exit("用法: led_control.py load <点阵文件> <槽位> [--channel hid]")
            cells = load_grid_file(args[0])
            slot = int(args[1])
            if not 0 <= slot <= 15:
                sys.exit("槽位须 0..15")
            print(ch.pattern_load(slot, cells))

        elif cmd == "frame":
            if not args:
                sys.exit("用法: led_control.py frame <槽位> [亮度] [颜色]")
            slot = int(args[0])
            color = parse_color(args[2]) if len(args) > 2 else COLORS["WHITE"]
            b = int(args[1]) if len(args) > 1 else (bright if bright is not None else 96)
            ch.strip(pixels, b)
            print(ch.led(9, slot, b, color))
            print("已显示帧槽位 %d 颜色%s 亮度%d" % (slot, color, b))

        elif cmd == "stream":
            if not args:
                sys.exit("用法: led_control.py stream <slide|comet|breath> [fps] [颜色] [亮度]")
            if ch.channel != "hid":
                sys.exit("stream 实时帧流仅 HID 通道支持 (--channel hid)")
            effect = args[0].lower()
            fps = int(args[1]) if len(args) > 1 else 30
            color = parse_color(args[2]) if len(args) > 2 else COLORS["BLUE"]
            b = int(args[3]) if len(args) > 3 else (bright if bright is not None else 96)
            n = stream_run(ch, pixels, effect, fps=fps, duration=duration,
                           color=color, bright=b)
            print("stream %s 结束: %d 帧 @%dfps, %d颗" % (effect, n, fps, pixels))

        elif cmd == "stream_scroll":
            if not args:
                sys.exit("用法: led_control.py stream_scroll <源> [fps] [颜色] [left|right]")
            if ch.channel != "hid":
                sys.exit("stream_scroll 实时帧流仅 HID 通道支持 (--channel hid)")
            src = args[0]
            fps = int(args[1]) if len(args) > 1 else 12
            color = parse_color(args[2]) if len(args) > 2 else COLORS["BLUE"]
            direction = args[3].lower() if len(args) > 3 else "right"
            if direction not in ("left", "right"):
                sys.exit("方向须为 left|right")
            grid = source_to_grid(src)
            b = bright if bright is not None else 96
            n = stream_scroll_grid(ch, grid, direction, fps, duration, color, b)
            print("stream_scroll %s 结束: %d 帧 @%dfps 方向=%s" %
                  (src.upper(), n, fps, direction))

        elif cmd == "scroll":
            if len(args) < 2:
                sys.exit("用法: led_control.py scroll <up|down|left|right> <源> [速度ms] [颜色]")
            direction = args[0].lower()
            if direction not in SCROLL_DIRS:
                sys.exit("方向须为: %s" % " ".join(SCROLL_DIRS))
            src = args[1]
            speed_ms = args[2] if len(args) > 2 else None
            color = parse_color_or_random(args[3]) if len(args) > 3 else COLORS["CYAN"]
            b = bright if bright is not None else 96
            interval, actual_ms = parse_speed(speed_ms)
            grid = source_to_grid(src)
            frames = make_scroll_frames(grid, direction)
            ch.strip(pixels, b)
            # 先用 SET_LED 把当前亮度写进 gEffect, 再写帧 + 配置播放
            ch.led(9, 0, b, color)
            print(write_frames(ch, frames, slot=0))
            # 0x13: slot=0 自定义, frames=8, interval, reverse=0, 主色
            # RGB 全 0 让固件沿用 gEffect 主色; 这里传 color 以显式覆盖
            print(ch.pattern_cfg(0, 8, interval, 0, color))
            print("已启动 %s 翻滚: 源=%s 速度=%dms/帧 颜色%s 亮度%d" %
                  (direction.upper(), src.upper(), actual_ms, color, b))

        else:
            sys.exit("未知命令: %s. 用 --help 看用法" % cmd)
    finally:
        ch.close()
    # 纯查询命令不冻结状态灯的 idle (查个 info 不该让休闲态停 10 分钟)
    if _MANUAL and cmd not in ("info", "version", "ver", "boards", "help"):
        _write_manual_hold()


def load_grid_file(path):
    import os
    if not os.path.exists(path):
        sys.exit("点阵文件不存在: %s" % path)
    with open(path, encoding="utf-8") as fp:
        lines = fp.readlines()
    return parse_grid(lines, PALETTE)


def font_to_grid(glyph):
    """把 5x7 字模(5 列字节)居中映射到 8x8 点阵."""
    # glyph: 7 个 5-bit 行, bit4=最左列 -> 转成 8 宽居中
    cells = []
    for row in glyph:
        bits = [(row >> (4 - c)) & 1 for c in range(5)]  # 5 列
        padded = [0, 0] + bits + [0]  # 左2 + 5 + 右1 = 8, 大致居中
        cells.extend(padded)
    cells.extend([0] * 8)  # 第8行留空
    return cells[:64]


def source_to_grid(src, random_density=0.35):
    """把源名转成 8x8 网格 (list of 8 rows, 每格 0/1).
    src: 内置图形名 / 单个字符 / RANDOM(随机点阵).
    """
    key = src.upper().strip()
    if key in GRAPHICS:
        return [[1 if ch != "." else 0 for ch in row] for row in GRAPHICS[key]]
    if len(key) == 1 and key in FONT5x7:
        cells = font_to_grid(FONT5x7[key])
        return [cells[r * 8:(r + 1) * 8] for r in range(8)]
    if key in ("RANDOM", "RND", "NOISE"):
        import random
        return [[1 if random.random() < random_density else 0 for _ in range(8)]
                for _ in range(8)]
    sys.exit("未知滚动源: %s (可用图形名/单字符/RANDOM)" % src)


def make_scroll_frames(grid, direction, palette=1):
    """把 8x8 网格平移生成 8 帧 (每帧 64 个调色板索引), 首尾相接循环.
    direction: up/down/left/right. 帧 k 平移 k 格, 8 帧一个周期回到原位.
    """
    frames = []
    for k in range(8):
        cells = [0] * 64
        for r in range(8):
            for c in range(8):
                if not grid[r][c]:
                    continue
                if direction == "up":
                    nr, nc = (r - k) % 8, c
                elif direction == "down":
                    nr, nc = (r + k) % 8, c
                elif direction == "left":
                    nr, nc = r, (c - k) % 8
                else:  # right
                    nr, nc = r, (c + k) % 8
                cells[nr * 8 + nc] = palette
        frames.append(cells)
    return frames


def write_frames(ch, frames, slot=0):
    """连续写入多帧到自定义帧槽位 (每帧两包, 帧号=数组索引)."""
    for fi, cells in enumerate(frames):
        if fi >= 8:
            break  # 固件上限 8 帧
        # 逐帧写, 帧号 = 数组索引 (pattern_load 固定写 slot0, 故此处直写 0x12)
        for half in (0, 1):
            if ch.channel == "hid":
                resp = ch._hid_cmd(0x12, [fi, half] + list(cells[half * 32:(half + 1) * 32]))
                if not resp or resp[1] != 0x06 or resp[2] != 0:
                    return "ERR: 帧%d第%d包写入失败" % (fi, half)
            else:
                return "ERR: 自定义帧写入仅 HID 支持"
    return "OK: 已写入 %d 帧" % min(len(frames), 8)


def parse_speed(value, default_ms=120):
    """速度: 毫秒数 -> interval(10ms单位, 1..255). 越小越快."""
    if value is None:
        ms = default_ms
    else:
        ms = int(value)
    interval = max(1, min(255, ms // 10))
    return interval, interval * 10


# 8x8 外圈路径 (顺时针, 从左上角开始): 上边 -> 右边 -> 下边 -> 左边, 共 28 格
PATH_8X8 = (
    [(0, c) for c in range(8)] +            # 上边 →
    [(r, 7) for r in range(1, 8)] +         # 右边 ↓
    [(7, c) for c in range(6, -1, -1)] +    # 下边 ←
    [(r, 0) for r in range(6, 0, -1)]       # 左边 ↑
)


def rainbow_chase(ch, duration=8.0, step_ms=80, bright=96, period=2600,
                  pixels=64, fade_ms=600, chase="perimeter"):
    """七彩跑马: 单颗灯移动, 颜色随时间循环变化.

    原理:
      - 固件 SINGLE 模式(mode=1, param=像素序号)每次 Apply 先 RGB_LED_Clear()
        再亮一颗 -> 上位机每步改 param 即单颗移动, 无残影;
      - 颜色用 HSV 色相循环(period 毫秒转一圈), 每步下发一次;
      - 路径由板级 chase 决定: perimeter=8x8 四边绕圈, linear=沿灯带线形跑;
      - 前 fade_ms 毫秒亮度从 0 线性爬升到目标(淡入), 状态切换时进场柔和无闪动。
    duration<=0 表示无限循环(状态灯后台进程用, 由下一状态切换时终止)。
    """
    import time
    if chase == "perimeter" and pixels == 64:
        path = [r * 8 + c for (r, c) in PATH_8X8]
    else:
        path = list(range(pixels))
    n = 0
    t0 = time.time()
    try:
        while duration <= 0 or (time.time() - t0) < duration:
            idx = path[n % len(path)]
            h = ((time.time() - t0) / (period / 1000.0) * 360.0) % 360.0
            r, g, b = _hsv_to_rgb(h, 1.0, 1.0)
            f = min(1.0, (time.time() - t0) / (fade_ms / 1000.0)) if fade_ms > 0 else 1.0
            br = int(bright * f)
            if ch.channel == "cdc":
                ch.s.write(("AT+LED=1,%d,%d,%d,%d,%d\r\n" %
                            (idx, br, r, g, b)).encode())
            else:
                ch.h.write(frame(0x0E, [1, idx, br, r, g, b]))
            n += 1
            # 定期清理 ACK/回显, 防止 hidapi/串口缓冲堆积
            if n % 16 == 0:
                if ch.channel == "hid":
                    ch._flush_hid()
                else:
                    ch.s.reset_input_buffer()
            time.sleep(step_ms / 1000.0)
    except KeyboardInterrupt:
        pass
    return n


def rainbow_breath(ch, duration=8.0, period=2600, bright=200, step_ms=30,
                   grade=None, fade_ms=600):
    """幻彩呼吸: 下发 BREATH 呼吸灯模式, 循环改变 RGB 颜色实现"颜色在变 + 明暗呼吸"。

    原理:
      - BREATH 模式(mode=3)的呼吸亮度由固件按 now_ms 三角波自主计算, 平滑连续;
        呼吸周期由档位 grade 决定: 0=3400 1=2600 2=1800 3=1200 4=4800 5=6400ms(需固件
        2026-12-15 及以后版本, 旧固件 grade>3 会回落到 3400ms 档), 默认 1;
      - 每 step_ms 用 HSV 循环色相生成新颜色, 经 0x0E 下发 (mode/param 不变);
      - RGB_PATTERN_Apply 只在 mode/param 变化时重置相位 -> 保持 mode=3/param 固定,
        呼吸不中断, 只换颜色 -> 幻彩呼吸;
      - 前 fade_ms 毫秒亮度上限从 0 线性爬升到目标(淡入), 状态切换时进场柔和无闪动。
    step_ms 取 30 (与固件 BREATH 刷新率相同), 太慢颜色会跳。
    """
    import math
    import time
    if grade is None:
        grade = 1
    n = 0
    t0 = time.time()
    try:
        # duration<=0 表示无限循环(状态灯后台进程用, 由下一状态切换时终止)
        while duration <= 0 or (time.time() - t0) < duration:
            # HSV 色相循环: 一个周期转一圈 (红->黄->绿->青->蓝->紫->红)
            h = ((time.time() - t0) / (period / 1000.0) * 360.0) % 360.0
            r, g, b = _hsv_to_rgb(h, 1.0, 1.0)
            f = min(1.0, (time.time() - t0) / (fade_ms / 1000.0)) if fade_ms > 0 else 1.0
            br = int(bright * f)
            if ch.channel == "cdc":
                ch.s.write(("AT+LED=3,%d,%d,%d,%d,%d\r\n" %
                            (grade, br, r, g, b)).encode())
            else:
                ch.h.write(frame(0x0E, [3, grade, br, r, g, b]))
            n += 1
            # 定期清理 ACK/回显, 防止 hidapi/串口缓冲堆积
            if n % 16 == 0:
                if ch.channel == "hid":
                    ch._flush_hid()
                else:
                    ch.s.reset_input_buffer()
            time.sleep(step_ms / 1000.0)
    except KeyboardInterrupt:
        pass
    return n


def _stream_slide(npx, phase):
    """滑动亮度波: 主色 25/50/75/100% 四级灰阶沿条滑动 (调色板索引 12..15)."""
    return [12 + ((i * 4 + phase) % 4) for i in range(npx)]


def _stream_comet(npx, head):
    """彗星: 亮头 + 3 格递减尾迹 (15/14/13/12), 其余全灭."""
    pal = [0] * npx
    for k in range(4):
        pal[(head - k) % npx] = 15 - k
    return pal


def _stream_breath_rgb(npx, pos, color, period_ms):
    """全局呼吸 (RGB24 编码): 三角波 0..1, x^2.2 感知曲线."""
    p = (pos % period_ms) / float(period_ms)
    tri = p if p < 0.5 else 1.0 - p
    v = tri ** 2.2
    return bytes(int(c * v) for c in color) * npx


def stream_run(ch, npx, effect, fps=30, duration=8.0, color=None, bright=96):
    """STREAM 实时帧流动画主循环. 仅 HID. 返回已发帧数.
    effect: slide(亮度波滑动) / comet(彗星跑点) / breath(全局呼吸)."""
    import time as _t
    color = color or COLORS["BLUE"]
    period_ms = 2600
    # 主色/亮度写进固件 gEffect (stream 调色板与 PATTERN 共用一套调色板)
    ch.strip(npx, bright)
    ch.led(0, 0, bright, color)          # OFF 模式顺带设置颜色/亮度
    if not ch.stream_probe(npx):
        ch.off()
        sys.exit("固件不支持 STREAM(0x14), 需要 >= 2.1-STREAM")
    n = 0
    phase = 0
    t0 = _t.perf_counter()
    try:
        while duration <= 0 or (_t.perf_counter() - t0) < duration:
            k = n + 1
            if effect == "slide":
                buf = _stream_slide(npx, phase)
            elif effect == "comet":
                buf = _stream_comet(npx, phase % npx)
            elif effect == "breath":
                buf = _stream_breath_rgb(npx, int((_t.perf_counter() - t0) * 1000),
                                         color, period_ms)
            else:
                sys.exit("未知 stream 效果: %s (可用: slide/comet/breath)" % effect)
            ch.stream_frame(buf, enc=1 if effect == "breath" else 0)
            n = k
            phase += 2
            # 定期清 ACK 防堆积
            if n % 32 == 0:
                ch._flush_hid()
            target = t0 + n / float(fps)
            d = target - _t.perf_counter()
            if d > 0:
                _t.sleep(d)
    except KeyboardInterrupt:
        pass
    # 收尾: 全灭帧 + 熄灯
    ch.stream_frame(bytes(npx))
    ch.off()
    return n


def stream_scroll_grid(ch, grid, direction, fps, duration, color, bright):
    """STREAM 整帧流: 源图形滑入/滑出式滚动 (非环绕), 逐帧上位机生成.
    direction=right: 从左屏外滑入, 右屏外滑出; left 反向.
    """
    import time as _t
    palette = 1                       # 主色调色板索引, 颜色由 ch.led() 设定
    w = 8
    if direction == "right":
        offsets = range(-w, w + 1)
    else:
        offsets = range(w, -w - 1, -1)
    ch.strip(64, bright)
    ch.led(0, 0, bright, color)
    if not ch.stream_probe(64):
        ch.off()
        sys.exit("固件不支持 STREAM(0x14), 需要 >= 2.1-STREAM")
    n = 0
    t0 = _t.perf_counter()
    try:
        while duration <= 0 or (_t.perf_counter() - t0) < duration:
            off = offsets[n % len(offsets)]
            cells = [0] * 64
            for r in range(8):
                for c in range(8):
                    if not grid[r][c]:
                        continue
                    nc = c + off
                    if 0 <= nc < 8:
                        cells[r * 8 + nc] = palette
            ch.stream_frame(cells, enc=0)
            n += 1
            if n % 32 == 0:
                ch._flush_hid()
            target = t0 + n / float(fps)
            d = target - _t.perf_counter()
            if d > 0:
                _t.sleep(d)
    except KeyboardInterrupt:
        pass
    finally:
        ch.stream_frame(bytes(64))
        ch.off()
    return n


def _hsv_to_rgb(h, s, v):
    """h: 0..360, s/v: 0..1 -> (r,g,b) 0..255."""
    c = v * s
    x = c * (1 - abs((h / 60.0) % 2 - 1))
    m = v - c
    if h < 60:   r, g, b = c, x, 0
    elif h < 120: r, g, b = x, c, 0
    elif h < 180: r, g, b = 0, c, x
    elif h < 240: r, g, b = 0, x, c
    elif h < 300: r, g, b = x, 0, c
    else:        r, g, b = c, 0, x
    return (int((r + m) * 255), int((g + m) * 255), int((b + m) * 255))


def parse_color_or_random(value):
    """颜色名/RGB, 或 RANDOM 时随机取一个预设色."""
    v = (value or "").upper().strip()
    if v in ("RANDOM", "RND", "?"):
        import random
        return random.choice(list(COLORS.values()))
    return parse_color(value)


# 5x7 字母数字字库 (每行 5 bit, bit4=左). 详见 references/patterns.md
FONT5x7 = {
    "A": [0x0E, 0x11, 0x11, 0x1F, 0x11, 0x11, 0x11],
    "B": [0x1E, 0x11, 0x11, 0x1E, 0x11, 0x11, 0x1E],
    "C": [0x0E, 0x11, 0x10, 0x10, 0x10, 0x11, 0x0E],
    "D": [0x1E, 0x11, 0x11, 0x11, 0x11, 0x11, 0x1E],
    "E": [0x1F, 0x10, 0x10, 0x1E, 0x10, 0x10, 0x1F],
    "F": [0x1F, 0x10, 0x10, 0x1E, 0x10, 0x10, 0x10],
    "G": [0x0E, 0x11, 0x10, 0x17, 0x11, 0x11, 0x0E],
    "H": [0x11, 0x11, 0x11, 0x1F, 0x11, 0x11, 0x11],
    "I": [0x0E, 0x04, 0x04, 0x04, 0x04, 0x04, 0x0E],
    "J": [0x07, 0x02, 0x02, 0x02, 0x02, 0x12, 0x0C],
    "K": [0x11, 0x12, 0x14, 0x18, 0x14, 0x12, 0x11],
    "L": [0x10, 0x10, 0x10, 0x10, 0x10, 0x10, 0x1F],
    "M": [0x11, 0x1B, 0x15, 0x15, 0x11, 0x11, 0x11],
    "N": [0x11, 0x19, 0x15, 0x13, 0x11, 0x11, 0x11],
    "O": [0x0E, 0x11, 0x11, 0x11, 0x11, 0x11, 0x0E],
    "P": [0x1E, 0x11, 0x11, 0x1E, 0x10, 0x10, 0x10],
    "Q": [0x0E, 0x11, 0x11, 0x11, 0x15, 0x12, 0x0D],
    "R": [0x1E, 0x11, 0x11, 0x1E, 0x14, 0x12, 0x11],
    "S": [0x0F, 0x10, 0x10, 0x0E, 0x01, 0x01, 0x1E],
    "T": [0x1F, 0x04, 0x04, 0x04, 0x04, 0x04, 0x04],
    "U": [0x11, 0x11, 0x11, 0x11, 0x11, 0x11, 0x0E],
    "V": [0x11, 0x11, 0x11, 0x11, 0x11, 0x0A, 0x04],
    "W": [0x11, 0x11, 0x11, 0x15, 0x15, 0x1B, 0x11],
    "X": [0x11, 0x11, 0x0A, 0x04, 0x0A, 0x11, 0x11],
    "Y": [0x11, 0x11, 0x0A, 0x04, 0x04, 0x04, 0x04],
    "Z": [0x1F, 0x01, 0x02, 0x04, 0x08, 0x10, 0x1F],
    "0": [0x0E, 0x11, 0x13, 0x15, 0x19, 0x11, 0x0E],
    "1": [0x04, 0x0C, 0x04, 0x04, 0x04, 0x04, 0x0E],
    "2": [0x0E, 0x11, 0x01, 0x02, 0x04, 0x08, 0x1F],
    "3": [0x1F, 0x02, 0x04, 0x06, 0x01, 0x11, 0x0E],
    "4": [0x02, 0x06, 0x0A, 0x12, 0x1F, 0x02, 0x02],
    "5": [0x1F, 0x10, 0x1E, 0x01, 0x01, 0x11, 0x0E],
    "6": [0x06, 0x08, 0x10, 0x1E, 0x11, 0x11, 0x0E],
    "7": [0x1F, 0x01, 0x02, 0x04, 0x08, 0x08, 0x08],
    "8": [0x0E, 0x11, 0x11, 0x0E, 0x11, 0x11, 0x0E],
    "9": [0x0E, 0x11, 0x11, 0x0F, 0x01, 0x02, 0x0C],
}


_MANUAL = False   # 命令行直接调用时置 True; status_light 复用 run() 时不置位

# 会改变灯效的命令 (手动下发即暂停 hook 状态灯; info/version/boards 除外)
LIGHT_CMDS = ("off", "mode", "rgbw", "channel", "fx", "shape", "rainbow",
              "rainbow_breath", "char", "draw", "load", "frame",
              "stream", "stream_scroll", "scroll")


def _pause_status_light():
    """手动灯效命令自动暂停 hook 状态灯 (status_map.json enabled=False).
    hook 下次触发即整体让路(不再限时 idle_hold), 恢复: status_light.py enable.
    静默失败, 不影响灯效主流程."""
    try:
        import json
        d = os.path.join(os.path.expanduser("~"), ".workbuddy", "agent-pixel")
        p = os.path.join(d, "status_map.json")
        if not os.path.exists(p):
            return   # 状态灯从未安装, 无需暂停
        with open(p, encoding="utf-8") as f:
            cfg = json.load(f)
        if not cfg.get("enabled", True):
            return   # 已暂停过, 不重复提示
        cfg["enabled"] = False
        with open(p, "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)
        print("hook 状态灯已自动暂停 (恢复: python status_light.py enable)")
    except Exception:
        pass


def _write_manual_hold():
    """手动下发成功后记录时间戳. status_light 据此在保持窗口内跳过 idle
    (空闲状态优先级最低, 不覆盖手动设置的灯效). 静默失败, 不影响主流程."""
    try:
        d = os.path.join(os.path.expanduser("~"), ".workbuddy", "agent-pixel")
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, "manual_hold.json"), "w", encoding="utf-8") as f:
            f.write('{"ts": %.1f}' % time.time())
    except Exception:
        pass


def run(argv):
    """供 status_light.py 复用: 执行一组 led_control 参数, 返回 (ok, output).

    不改动 main() 现有行为; 通过临时替换 sys.argv + 重定向 stdout 实现复用。
    hook 路径里任何异常都被吞掉, 绝不抛给调用方(钩子恒 0 的前提)。
    """
    import contextlib
    import io
    old_argv = sys.argv
    sys.argv = ["led_control.py"] + [str(x) for x in argv]
    out = io.StringIO()
    try:
        with contextlib.redirect_stdout(out):
            try:
                main()
            except SystemExit as e:
                if e.code not in (None, 0):
                    return (False, "参数错误: %s" % e.code)
        return (True, out.getvalue().strip())
    except BaseException as e:
        return (False, "%s: %s" % (type(e).__name__, e))
    finally:
        sys.argv = old_argv


if __name__ == "__main__":
    _MANUAL = True
    main()

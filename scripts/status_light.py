#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""AgentPixel 状态灯 —— 把 WorkBuddy / Codex 会话状态映射到灯效。

两种用法
--------
1) 作为 hook 被自动调用（不需人工干预）:
     status_light.py --agent workbuddy --event PreToolUse
     status_light.py --agent codex --state idle
   事件经 WB_EVENTS / CODEX_EVENTS 翻译成状态, 再查映射表设灯效。
   hook 路径全程静默、退出码恒 0 —— 灯板没插也绝不卡住 Agent。

2) 作为配置命令（用户/模型直接调用）:
     status_light.py show                          查看映射表
     status_light.py set idle "mode BREATH GREEN 40"   改某状态灯效
     status_light.py apply busy                    手动触发(测试)
     status_light.py enable | disable              开/关状态灯
     status_light.py install | uninstall           注册/卸载 hooks

映射表存 ~/.workbuddy/agent-pixel/status_map.json (用户态, 升级 skill 不丢)。
默认: running/busy=七彩跑马(单颗沿四边绕圈), waiting=青色呼吸,
      idle=绿色慢呼吸(6400ms, 固件自主播放), offline=熄灯。灯效值就是 led_control.py 的参数串。
切换柔和: 长时灯效启动带 600ms 亮度淡入, 避免状态切换闪动。
"""
import json
import os
import shlex
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import led_control as LC  # noqa: E402

CONFIG_PATH = os.path.join(os.path.expanduser("~"), ".workbuddy",
                           "agent-pixel", "status_map.json")
PID_FILE = os.path.join(os.path.dirname(CONFIG_PATH), "effect.pid")
HOLD_FILE = os.path.join(os.path.dirname(CONFIG_PATH), "manual_hold.json")
GROUP = "agent-pixel-status-light"

# 长时灯效: 上位机持续刷帧, 必须用后台进程承载(hook 10s 超时内必须秒回)。
# 下一状态切换时 kill 旧进程。mode/shape/scroll 等固件自主播放的模式是一次性命令, 不在此列。
LONG_EFFECTS = ("rainbow", "rainbow_breath")
AGENTS = ("workbuddy", "codex", "qoder")
STATES = ("running", "busy", "waiting", "idle", "offline")
ALIAS = {
    "run": "running", "start": "running", "starting": "running",
    "work": "busy", "working": "busy", "prompt": "busy",
    "wait": "waiting", "notification": "waiting",
    "done": "idle", "stop": "idle", "free": "idle",
    "off": "offline", "end": "offline",
}
# 板级默认映射: 每个板级一套, 切板级时自动切换(set-board 命令)。
# 8x8 点阵板沿用七彩跑马; 4路PWM 板用固件自主 fx 命令(一次下发, 不占后台进程):
#   运行态(running/busy)=红色快闪, 休闲态(idle)=绿色呼吸 (2026-12-19 用户指定)。
_GRID8_MAP = {
    "running": "rainbow",                 # 七彩跑马: 单颗沿四边绕圈(后台进程)
    "busy": "rainbow",                    # 干活中: 七彩跑马, 单颗沿四边绕圈
    "waiting": "mode BREATH CYAN 40",     # 等待输入: 青色慢呼吸
    "idle": "mode BREATH GREEN 72 5",     # 绿色慢呼吸(grade5=6400ms), 固件自主播放
    "offline": "off",                     # 会话结束: 熄灯
}
_PWM4_MAP = {
    # speed=周期*20ms: BLINK 5 -> 100ms 快闪; BREATH 150 -> 3s 呼吸
    "running": "fx BLINK 5 0 255 RED",    # 运行态: 红色快闪
    "busy": "fx BLINK 5 0 255 RED",       # 干活中: 红色快闪
    "waiting": "fx BLINK 40 0 200 CYAN",  # 等待: 青色慢闪(800ms)
    "idle": "fx BREATH 150 0 200 GREEN",  # 休闲态: 绿色呼吸(3s, 固件自主)
    "offline": "off",                     # 会话结束: 熄灯
}
BOARD_DEFAULT_MAPS = {
    "square_8_8": _GRID8_MAP,
    "singlerow_18": _GRID8_MAP,
    "rgbw_4pwm": _PWM4_MAP,
    "double_rgb": _PWM4_MAP,
}
DEFAULT_MAP = _GRID8_MAP   # 向后兼容引用
DEFAULT_CFG = {
    "enabled": True,
    "channel": "auto",        # HID 优先, 找不到退化 CDC(dongle 双通道)
    "board": "square_8_8",    # 板级: square_8_8 / singlerow_18 / rgbw_4pwm / double_rgb
    "map_board": "square_8_8",# 当前 map 属于哪个板级; 与 board 不符时按新板级重置
    "brightness": 96,
    "pixels": None,           # None=跟随板级颗数; 填数字则显式覆盖
    "dedupe_sec": 2,          # 同状态在窗口内重复触发则跳过(防高频 hook 刷屏)
    "idle_hold_sec": 600,     # 手动下发灯效后的保持窗口, 期间 idle 不覆盖(优先级最低)
    "map": DEFAULT_MAP,
    "last_state": "",
    "last_ts": 0,
}

# 事件 → 状态。WORK / CODEX 分开, 因为两者事件集不同。
WB_EVENTS = {
    "SessionStart": "running",
    "UserPromptSubmit": "busy",
    "PreToolUse": "busy",
    "PostToolUse": "busy",
    "Notification": "waiting",
    "Stop": "idle",
    "SessionEnd": "offline",
}
CODEX_EVENTS = {
    "SessionStart": "running",
    "UserPromptSubmit": "busy",
    "PreToolUse": "busy",
    "PostToolUse": "busy",
    "PermissionRequest": "waiting",
    "Notification": "waiting",
    "PreCompact": "busy",
    "SubagentStart": "busy",
    "SubagentStop": "busy",
    "Stop": "idle",
    "SessionEnd": "offline",
}
EVENT_TABLES = {"workbuddy": WB_EVENTS, "codex": CODEX_EVENTS}


def say(s):
    """pythonw.exe 下 sys.stdout 是 None, print 会炸 —— 必须兜住。"""
    try:
        sys.stdout.write(str(s) + "\n")
        sys.stdout.flush()
    except Exception:
        pass


def _read_effect():
    """读后台灯效记录 -> (pid, state)。旧格式(纯PID)或损坏文件返回 (0, '')。"""
    try:
        with open(PID_FILE, encoding="utf-8") as f:
            d = json.load(f)
        return int(d.get("pid") or 0), str(d.get("state") or "")
    except Exception:
        return 0, ""


def _pid_alive(pid):
    if not pid:
        return False
    try:
        import ctypes
        k32 = ctypes.windll.kernel32
        h = k32.OpenProcess(0x1000, False, pid)   # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return False
        code = ctypes.c_ulong()
        ok = bool(k32.GetExitCodeProcess(h, ctypes.byref(code)))
        k32.CloseHandle(h)
        return ok and code.value == 259           # STILL_ACTIVE
    except Exception:
        return False


def _kill_stale_effect():
    """终止上一个长时灯效后台进程(换状态/熄灯前必须调)。"""
    pid, _st = _read_effect()
    if not pid:
        return
    if _pid_alive(pid):
        try:
            subprocess.run(["taskkill", "/PID", str(pid), "/F"],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except Exception:
            pass
    try:
        os.remove(PID_FILE)
    except Exception:
        pass


def _spawn_effect(tokens, cfg, state):
    """把长时灯效拉起为脱离会话的后台进程(pythonw, 无窗口, 不随 hook 退出)。
    返回 (ok, message)。"""
    _kill_stale_effect()
    run_args = [os.path.join(HERE, "led_control.py")] + list(tokens)
    # 用户未显式指定的通用选项由全局配置补齐。
    # --board 决定颗数/布局/跑马路径; --pixels 仅在显式配置时才注入覆盖板级默认。
    inject = [("--channel", cfg.get("channel") or "auto"),
              ("--board", cfg.get("board") or "square_8_8"),
              ("--bright", str(cfg.get("brightness", 96)))]
    if cfg.get("pixels") is not None:
        inject.append(("--pixels", str(cfg["pixels"])))
    for flag, val in inject:
        if flag not in run_args:
            run_args += [flag, val]
    if "--duration" not in run_args:
        run_args += ["--duration", "0"]           # 无限循环, 直到下一状态切换
    flags = 0x00000008 | 0x08000000               # DETACHED_PROCESS | CREATE_NO_WINDOW
    try:
        proc = subprocess.Popen([_pythonw(), run_args[0]] + run_args[1:],
                                creationflags=flags,
                                stdin=subprocess.DEVNULL,
                                stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL,
                                close_fds=True)
    except Exception as e:
        return False, "长时灯效后台进程启动失败: %r" % (e,)
    try:
        os.makedirs(os.path.dirname(PID_FILE), exist_ok=True)
        with open(PID_FILE, "w", encoding="utf-8") as f:
            json.dump({"pid": proc.pid, "state": state}, f)
    except Exception:
        pass
    return True, "后台进程 PID=%d" % proc.pid


def normalize_state(s):
    s = (s or "").strip().lower()
    return ALIAS.get(s, s)


def _board_map(board):
    """取该板级的默认映射(未知板级退回 8x8)。"""
    return BOARD_DEFAULT_MAPS.get(board or "square_8_8", _GRID8_MAP)


def load_config():
    cfg = dict(DEFAULT_CFG)
    try:
        with open(CONFIG_PATH, encoding="utf-8") as f:
            user = json.load(f)
    except Exception:
        user = {}
    for k in ("enabled", "channel", "board", "map_board", "brightness", "pixels",
              "dedupe_sec", "idle_hold_sec", "last_state", "last_ts"):
        if k in user:
            cfg[k] = user[k]
    # 映射跟随板级: 默认用该板级的默认表; 仅当保存时的板级与当前一致,
    # 才用用户自定义 map 覆盖(切板级后旧映射不串到新板)。
    cfg["map"] = dict(_board_map(cfg["board"]))
    if (user.get("map_board") == cfg["board"] and isinstance(user.get("map"), dict)):
        for state, spec in user["map"].items():
            if state in STATES and isinstance(spec, str):
                cfg["map"][state] = spec
    return cfg


def save_config(cfg):
    os.makedirs(os.path.dirname(CONFIG_PATH), exist_ok=True)
    with open(CONFIG_PATH, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)
        f.write("\n")


def apply_state(state, cfg=None, dedupe=False, save=True, bypass_hold=False):
    """执行一次状态→灯效映射。返回 (ok, message)。

    优先级: idle 最低。手动命令行(led_control.py)下发灯效后的 idle_hold_sec
    窗口内, hook 触发的 idle 不覆盖手动效果; running/busy/waiting 等更高
    优先级状态生效时自动解除保持。
    """
    cfg = cfg or load_config()
    state = normalize_state(state)
    if state not in STATES:
        return False, "未知状态: %s (可用 %s)" % (state, " ".join(STATES))
    if not cfg.get("enabled", True):
        return True, "状态灯已禁用, 跳过 %s" % state
    if (dedupe and state == cfg.get("last_state") and
            time.time() - float(cfg.get("last_ts") or 0) < float(cfg.get("dedupe_sec") or 0)):
        return True, "状态未变(%s), 跳过" % state
    if state == "idle" and not bypass_hold:
        hold_ts = _read_hold()
        remain = float(cfg.get("idle_hold_sec") or 600) - (time.time() - hold_ts)
        if hold_ts and remain > 0:
            return True, "手动灯效保持中(还剩 %ds), 跳过 idle" % int(remain)

    spec = cfg["map"].get(state, "")
    try:
        tokens = shlex.split(spec) if spec else []
    except Exception as e:
        return False, "灯效串解析失败: %s" % e

    first = tokens[0].lower() if tokens else ""
    if first in LONG_EFFECTS:
        # 长时灯效: 同状态的后台进程还活着 -> 跳过(防 Stop 事件反复 kill+重启)
        pid, pid_state = _read_effect()
        if pid and _pid_alive(pid) and pid_state == state:
            return True, "%s 后台灯效(PID %d)运行中, 跳过" % (state, pid)
        ok, out = _spawn_effect(tokens, cfg, state)
    elif not tokens or first == "off":
        # 熄灯不需要亮度/通道; 切走前也必须清后台进程
        _kill_stale_effect()
        ok, out = LC.run(["off"] + tokens[1:])
    else:
        # 一次性效果: 切走前清后台进程, 再由全局配置补齐通用选项(显式写的优先)
        _kill_stale_effect()
        inject = [("--channel", cfg.get("channel") or "auto"),
                  ("--board", cfg.get("board") or "square_8_8"),
                  ("--bright", str(cfg.get("brightness", 96)))]
        if cfg.get("pixels") is not None:
            inject.append(("--pixels", str(cfg["pixels"])))
        for flag, val in inject:
            if flag not in tokens:
                tokens += [flag, val]
        ok, out = LC.run(tokens)

    if ok and state != "idle":
        _clear_hold()   # 更高优先级状态生效, 解除手动保持

    if save:
        cfg["last_state"] = state
        cfg["last_ts"] = int(time.time())
        try:
            save_config(cfg)
        except Exception:
            pass
    return ok, "%s -> [%s] %s" % (state, spec or "off", out)


def _pythonw():
    """钩子由 GUI 拉起时用 pythonw, 避免弹黑框。"""
    p = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
    return p if os.path.isfile(p) else sys.executable


def _hook_exe():
    """hook 命令解释器: 环境变量覆盖 > PATH 上的 pythonw/python > 安装时解释器.
    用裸名走 PATH, python 升级/移动后不失效(升级后重跑 install 即可刷新)."""
    env = os.environ.get("AGENTPIXEL_PYTHON")
    if env:
        return env
    for name in ("pythonw.exe", "python"):
        for d in os.environ.get("PATH", "").split(os.pathsep):
            if os.path.isfile(os.path.join(d, name)):
                return name
    return _pythonw()


def _hook_native():
    """探测原生 hook 二进制 agent-pixel-hook.exe (v1.3.0+, 零 Python 依赖).
    优先级: 环境变量 > skill bin/ > 仓库 hook/target > 用户目录 bin/.
    AGENTPIXEL_FORCE_PYTHON_HOOK=1 强制走 Python hook."""
    if os.environ.get("AGENTPIXEL_FORCE_PYTHON_HOOK", "").strip().lower() in ("1", "true", "yes"):
        return None
    env = os.environ.get("AGENTPIXEL_HOOK_EXE")
    if env and os.path.isfile(env):
        return env
    here = os.path.dirname(os.path.abspath(__file__))
    cands = [
        os.path.join(here, "bin", "agent-pixel-hook.exe"),
        os.path.join(here, os.pardir, "bin", "agent-pixel-hook.exe"),
        os.path.join(here, os.pardir, "hook", "target", "x86_64-pc-windows-gnu",
                     "release", "agent-pixel-hook.exe"),
        os.path.join(here, os.pardir, "hook", "target", "release", "agent-pixel-hook.exe"),
        os.path.join(os.path.expanduser("~"), ".workbuddy", "agent-pixel", "bin",
                     "agent-pixel-hook.exe"),
    ]
    for c in cands:
        if os.path.isfile(c):
            return os.path.normpath(c)
    return None


def _hook_entry(agent, event):
    exe = _hook_native()
    if exe:
        cmd = '"%s" hook --agent %s --event %s' % (exe, agent, event)
    else:
        pyw = _hook_exe()
        script = os.path.abspath(__file__)
        cmd = '"%s" "%s" --agent %s --event %s' % (pyw, script, agent, event)
    return {
        "name": GROUP,
        "matcher": "*",
        "hooks": [{"command": cmd, "commandWindows": cmd,
                   "timeout": 10, "type": "command"}],
    }


def _read_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _write_json(path, obj):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)


def _read_hold():
    """手动灯效保持时间戳(led_control.py 命令行成功下发时写入). 无文件返回 0."""
    try:
        return float(_read_json(HOLD_FILE).get("ts") or 0)
    except Exception:
        return 0.0


def _clear_hold():
    try:
        os.remove(HOLD_FILE)
    except OSError:
        pass


def _install_one(path, agent, events):
    try:
        root = _read_json(path)
        original = _read_json(path)   # 备份必须是改前内容(引用会被就地修改)
    except Exception as e:
        return False, "%s 读取失败: %s" % (path, e)
    table = root.get("hooks")
    if not isinstance(table, dict):
        return False, "%s 无 hooks 表" % path
    changed = False
    for ev in events:
        groups = table.get(ev)
        if not isinstance(groups, list):
            continue                  # 该 Agent 没这个事件 → 跳过
        kept = [g for g in groups
                if not (isinstance(g, dict) and g.get("name") == GROUP)]
        kept.append(_hook_entry(agent, ev))
        if kept != groups:
            table[ev] = kept
            changed = True
    if not changed:
        return False, "已注册(无变化)"
    bak = path + ".bak-agent-pixel"
    if not os.path.exists(bak):
        try:
            _write_json(bak, original)
        except Exception:
            pass
    try:
        _write_json(path, root)
    except Exception as e:
        return False, "%s 写入失败: %s" % (path, e)
    return True, "已注册(备份 %s)" % bak


def _uninstall_one(path):
    try:
        root = _read_json(path)
    except Exception as e:
        return False, "%s 读取失败: %s" % (path, e)
    table = root.get("hooks")
    if not isinstance(table, dict):
        return False, "%s 无 hooks 表" % path
    changed = False
    for ev, groups in list(table.items()):
        if not isinstance(groups, list):
            continue
        kept = [g for g in groups
                if not (isinstance(g, dict) and g.get("name") == GROUP)]
        if kept != groups:
            table[ev] = kept
            changed = True
    if not changed:
        return False, "未注册(无变化)"
    try:
        _write_json(path, root)
    except Exception as e:
        return False, "%s 写入失败: %s" % (path, e)
    return True, "已卸载"


def install_command(on=True):
    home = os.path.expanduser("~")
    wb = os.path.join(home, ".workbuddy", "settings.json")
    codex = [os.path.join(home, ".codex", "hooks.json")]
    env_extra = os.environ.get("AGENTPIXEL_CODEX_HOOKS")
    if env_extra:
        codex.append(env_extra)
    done = []
    if os.path.isfile(wb):
        ok, msg = (_install_one(wb, "workbuddy", WB_EVENTS) if on
                   else _uninstall_one(wb))
        done.append("%s WorkBuddy %s: %s" % ("注册" if on else "卸载", wb, msg))
    else:
        done.append("跳过 WorkBuddy: %s 不存在" % wb)
    for p in codex:
        if not os.path.isfile(p):
            done.append("跳过 Codex: %s 不存在" % p)
            continue
        ok, msg = (_install_one(p, "codex", CODEX_EVENTS) if on
                   else _uninstall_one(p))
        done.append("%s Codex %s: %s" % ("注册" if on else "卸载", p, msg))
    done.append("Qoder: 未发现标准 hooks 配置, 用 --agent qoder --state ... 自行接入")
    for line in done:
        say(line)
    return 0


def print_usage():
    say("""AgentPixel 状态灯  (WorkBuddy / Codex 会话状态 -> 灯效)

配置命令:
  status_light.py show                            查看当前映射表
  status_light.py set-board <board>                切板级并重置为该板默认映射
  status_light.py set <state> <effect...>          改某状态的灯效(持久化)
  status_light.py apply <state>                    手动触发一次(测试)
  status_light.py enable | disable                 开 / 关状态灯
  status_light.py install | uninstall              注册 / 卸载 hooks

hook 入口(自动调用):
  status_light.py --agent workbuddy --event PreToolUse
  status_light.py --agent codex --state idle

状态: running  busy  waiting  idle  offline

默认映射:
  running  -> rainbow                 七彩跑马: 单颗灯沿四边绕圈, 颜色循环
  busy     -> rainbow                 同上
  waiting  -> mode BREATH CYAN 40      青色慢呼吸
  idle     -> mode BREATH GREEN 72 5   绿色慢呼吸(6400ms 固件自主播放, 低亮度)
  offline  -> off                      熄灯

长时灯效说明: rainbow / rainbow_breath 由后台进程持续刷帧(启动时 600ms 亮度淡入),
状态切换时自动终止; 模式/图案/翻滚等固件自主播放的效果是一次性命令, 不占后台进程。

优先级: idle 最低。手动 led_control.py 下发灯效后的 idle_hold_sec(默认 600s)
窗口内, hook 触发的 idle 不会覆盖手动效果; busy/running/waiting 生效即解除保持。
status_light.py apply <state> 显式测试不受保持窗口限制。

灯效值就是 led_control.py 的参数串, 例如:
  status_light.py set idle mode BREATH GREEN 40
  status_light.py set running scroll right STAR 100 RANDOM
  status_light.py set busy mode CHASE MAGENTA 160

配置文件: %s""" % CONFIG_PATH)


def config_command(sub, args):
    cfg = load_config()
    if sub == "show":
        say("配置文件: %s" % CONFIG_PATH)
        say("启用=%s 通道=%s 板级=%s(map来自=%s) 亮度=%s 颗数=%s 去重=%ss idle保持=%ss" %
            (cfg["enabled"], cfg["channel"], cfg.get("board") or "square_8_8",
             cfg.get("map_board") or "-",
             cfg["brightness"], cfg["pixels"] if cfg.get("pixels") is not None else "跟随板级",
             cfg["dedupe_sec"], cfg.get("idle_hold_sec") or 0))
        for s in STATES:
            say("  %-8s -> %s" % (s, cfg["map"].get(s, "")))
        return 0
    if sub == "set-board":
        if not args:
            say("用法: status_light.py set-board <板级>  (square_8_8|singlerow_18|rgbw_4pwm|double_rgb)")
            return 1
        board = args[0].lower().strip().replace("-", "_")
        import led_control as _lc
        try:
            board, _bdef = _lc.resolve_board(board)
        except SystemExit as e:
            say("未知板级: %s" % e)
            return 1
        cfg["board"] = board
        cfg["map_board"] = board          # 标记 map 已重置为该板级, 下次 load 不再用旧板自定义
        cfg["map"] = dict(_board_map(board))
        cfg["last_state"] = ""            # 清去重, 下一事件立即按新板级生效
        save_config(cfg)
        say("板级已切到 %s, 映射重置为该板默认:" % board)
        for s in STATES:
            say("  %-8s -> %s" % (s, cfg["map"][s]))
        return 0
    if sub == "status":
        import datetime
        ts = cfg.get("last_ts") or 0
        when = datetime.datetime.fromtimestamp(ts).strftime("%H:%M:%S") if ts else "-"
        say("启用=%s last_state=%s last_ts=%s(%s)" %
            (cfg["enabled"], cfg.get("last_state") or "-", ts or "-", when))
        return 0
    if sub == "set":
        if len(args) < 2:
            say("用法: status_light.py set <state> <effect...>")
            return 1
        state = normalize_state(args[0])
        if state not in STATES:
            say("未知状态: %s (可用 %s)" % (args[0], " ".join(STATES)))
            return 1
        spec = " ".join(args[1:]).strip()
        cfg["map"][state] = spec
        save_config(cfg)
        say("已设置 %s -> %s" % (state, spec))
        return 0
    if sub == "apply":
        if not args:
            say("用法: status_light.py apply <state>")
            return 1
        # save=True: 手动 apply 也更新 last_state; bypass_hold: 显式测试优先于保持窗口
        ok, msg = apply_state(args[0], cfg, dedupe=False, save=True, bypass_hold=True)
        say(msg)
        return 0 if ok else 1
    if sub in ("enable", "disable"):
        cfg["enabled"] = (sub == "enable")
        save_config(cfg)
        if sub == "enable":
            _clear_hold()   # 清掉手动保持窗口, 启用即刻接管
        say("状态灯已%s" % ("启用" if cfg["enabled"] else "禁用"))
        return 0
    say("未知配置命令: %s" % sub)
    return 1


def main():
    argv = sys.argv[1:]
    if not argv:
        print_usage()
        return 0
    sub = argv[0].lower()
    try:
        if sub in ("help", "-h", "--help"):
            print_usage()
            return 0
        if sub in ("show", "status", "set", "set-board", "apply", "enable", "disable"):
            return config_command(sub, argv[1:])
        if sub in ("install", "uninstall"):
            return install_command(sub == "install")

        # hook 模式: 解析 --agent / --state / --event / --task
        agent, state, event = None, None, None
        i = 0
        while i < len(argv):
            a = argv[i]
            if a in ("--agent", "--state", "--event", "--task") and i + 1 < len(argv):
                key, val = a[2:], argv[i + 1]
                if key == "agent":
                    agent = val
                elif key == "state":
                    state = val
                elif key == "event":
                    event = val
                i += 2
                continue
            i += 1
        if not state and event:
            table = EVENT_TABLES.get((agent or "workbuddy").lower(), WB_EVENTS)
            state = table.get(event)
        if not state:
            say("status_light: 需要 --state 或 --event")
            return 0
        ok, msg = apply_state(state, dedupe=True)
        if os.environ.get("AGENT_PIXEL_HOOK_DEBUG", "").strip().lower() in ("1", "true", "yes"):
            say("OK %s: %s" % (state, msg))
        return 0
    except BaseException as e:
        say("status_light 异常(已忽略): %r" % (e,))
        return 0


if __name__ == "__main__":
    try:
        rc = main()
    except BaseException as e:
        say("status_light 顶层异常(已忽略): %r" % (e,))
        rc = 0
    sys.exit(rc)   # ★ 放在 try 外, 免得 SystemExit(0) 被自己当成异常println

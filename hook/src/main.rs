//! agent-pixel-hook: AgentPixel 会话状态灯 hook 原生实现.
//! 逻辑与 scripts/status_light.py 的 hook 路径逐项对齐:
//!   stdin/argv 事件 -> 状态映射 -> 原生 HID 下发 (0x0E/0x15/0x16/0x17/0x10)
//! 长灯效(rainbow/rainbow_breath)由本 exe 自分离进程原生循环, 零 Python 依赖.
//! 全程静默, 退出码恒 0 (灯板没插/配置缺失都不阻塞 Agent).

#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use std::io::Write;
use std::path::PathBuf;
use std::process::{Command, Stdio};
use std::time::{Duration, Instant, SystemTime, UNIX_EPOCH};


// ---------------------------------------------------------------- 常量

const VID: u16 = 0x0C21;
const PID: u16 = 0x0130;

const MODE_OFF: u8 = 0;
const MODE_SINGLE: u8 = 1;
const MODE_BREATH: u8 = 3;

const FX_MODES: [(&str, u8); 8] = [
    ("STATIC", 16), ("BLINK", 17), ("BREATH", 18), ("HUEBREATH", 19),
    ("STROBE", 20), ("HEARTBEAT", 21), ("CROSSFADE", 22), ("HUECYCLE", 23),
];

const COLORS: [(&str, (u8, u8, u8)); 12] = [
    ("RED", (255, 0, 0)), ("GREEN", (0, 255, 0)), ("BLUE", (0, 0, 255)),
    ("YELLOW", (255, 255, 0)), ("CYAN", (0, 255, 255)), ("MAGENTA", (255, 0, 255)),
    ("WHITE", (255, 255, 255)), ("ORANGE", (255, 165, 0)), ("PURPLE", (128, 0, 255)),
    ("PINK", (255, 105, 180)), ("GOLD", (255, 215, 0)), ("LIME", (180, 255, 0)),
];

const ALIAS: [(&str, &str); 13] = [
    ("run", "running"), ("start", "running"), ("starting", "running"),
    ("work", "busy"), ("working", "busy"), ("prompt", "busy"),
    ("wait", "waiting"), ("notification", "waiting"),
    ("done", "idle"), ("stop", "idle"), ("free", "idle"),
    ("off", "offline"), ("end", "offline"),
];

const WB_EVENTS: [(&str, &str); 7] = [
    ("SessionStart", "running"), ("UserPromptSubmit", "busy"),
    ("PreToolUse", "busy"), ("PostToolUse", "busy"),
    ("Notification", "waiting"), ("Stop", "idle"), ("SessionEnd", "offline"),
];
const CODEX_EVENTS: [(&str, &str); 11] = [
    ("SessionStart", "running"), ("UserPromptSubmit", "busy"),
    ("PreToolUse", "busy"), ("PostToolUse", "busy"),
    ("PermissionRequest", "waiting"), ("Notification", "waiting"),
    ("PreCompact", "busy"), ("SubagentStart", "busy"), ("SubagentStop", "busy"),
    ("Stop", "idle"), ("SessionEnd", "offline"),
];

/// 8x8 四边绕圈路径 (28 格, 与 led_control.py PATH_8X8 一致)
fn path_8x8() -> Vec<u8> {
    let mut p = Vec::new();
    for c in 0..8 { p.push(c); }                       // 上边 →
    for r in 1..8 { p.push(r * 8 + 7); }               // 右边 ↓
    for c in (0..7).rev() { p.push(56 + c); }          // 下边 ←
    for r in (1..7).rev() { p.push(r * 8); }           // 左边 ↑
    p
}

// ---------------------------------------------------------------- 路径与日志

fn cfg_dir() -> PathBuf {
    let mut p = match std::env::var_os("USERPROFILE") {
        Some(h) => PathBuf::from(h),
        None => PathBuf::from("."),
    };
    p.push(".workbuddy");
    p.push("agent-pixel");
    p
}
fn cfg_path() -> PathBuf { cfg_dir().join("status_map.json") }
fn pid_path() -> PathBuf { cfg_dir().join("effect.pid") }
fn hold_path() -> PathBuf { cfg_dir().join("manual_hold.json") }
fn log_path() -> PathBuf { cfg_dir().join("hook.log") }

fn log(msg: &str) {
    let ts = SystemTime::now().duration_since(UNIX_EPOCH)
        .map(|d| d.as_secs()).unwrap_or(0);
    if let Ok(mut f) = std::fs::OpenOptions::new()
        .create(true).append(true).open(log_path())
    {
        let _ = writeln!(f, "[{} {:?}] {}", ts, std::process::id(), msg);
    }
}

/// stdout 兜底: GUI 子系统下句柄可能为 NULL, 直接写会失败(不 panic, 忽略).
fn say(s: &str) {
    let _ = std::io::stdout().write_all(format!("{}\n", s).as_bytes());
    let _ = std::io::stdout().flush();
}

// ---------------------------------------------------------------- 协议帧

fn frame(cmd: u8, payload: &[u8]) -> [u8; 64] {
    let mut f = [0u8; 64];
    f[0] = 0x55;
    f[1] = cmd;
    for (i, b) in payload.iter().take(60).enumerate() {
        f[2 + i] = *b;
    }
    let mut x = 0u8;
    for b in f.iter().take(63).skip(1) {
        x ^= *b;
    }
    f[63] = x;
    f
}

fn hsv_to_rgb(h: f64) -> (u8, u8, u8) {
    let c = 1.0f64;
    let x = c * (1.0 - ((h / 60.0) % 2.0 - 1.0).abs());
    let (r, g, b) = if h < 60.0 { (c, x, 0.0) }
        else if h < 120.0 { (x, c, 0.0) }
        else if h < 180.0 { (0.0, c, x) }
        else if h < 240.0 { (0.0, x, c) }
        else if h < 300.0 { (x, 0.0, c) }
        else { (c, 0.0, x) };
    ((r * 255.0) as u8, (g * 255.0) as u8, (b * 255.0) as u8)
}

fn parse_color(s: &str) -> Option<(u8, u8, u8)> {
    let up = s.trim().to_uppercase();
    for (n, rgb) in COLORS.iter() {
        if *n == up {
            return Some(*rgb);
        }
    }
    if let Some(hex) = up.strip_prefix("0X") {
        if hex.len() == 6 {
            if let Ok(v) = u32::from_str_radix(hex, 16) {
                return Some(((v >> 16) as u8, (v >> 8) as u8, v as u8));
            }
        }
        return None;
    }
    let p: Vec<u8> = up.split(',').filter_map(|x| x.trim().parse().ok()).collect();
    if p.len() == 3 { Some((p[0], p[1], p[2])) } else { None }
}

// ---------------------------------------------------------------- HID

struct Led {
    dev: hidapi::HidDevice,
    remap_gb: bool,
}

impl Led {
    /// 打开目标板: 枚举全部 0C21:0130 HID, 逐个 INFO 读板型标签,
    /// 选 '4PWM'(board_4pwm=true) 或非 4PWM(square_8_8). 双板同插不歧义.
    fn open(board_4pwm: bool) -> Option<Led> {
        let api = hidapi::HidApi::new().ok()?;
        let infos: Vec<hidapi::DeviceInfo> = api.device_list()
            .filter(|i| i.vendor_id() == VID && i.product_id() == PID
                        && i.interface_number() == 0)
            .cloned().collect();
        let mut fallback: Option<hidapi::DeviceInfo> = None;
        for info in &infos {
            if fallback.is_none() {
                fallback = Some(info.clone());
            }
            let dev = match info.open_device(&api) {
                Ok(d) => d,
                Err(_) => continue,
            };
            // INFO 探测
            let _ = dev.write(&frame(0x0B, &[]));
            let mut buf = [0u8; 64];
            let deadline = Instant::now() + Duration::from_millis(300);
            let mut tag = String::new();
            while Instant::now() < deadline {
                if dev.read_timeout(&mut buf, 60).unwrap_or(0) > 0 && buf[0] == 0x55 {
                    tag = String::from_utf8_lossy(&buf[15..19])
                        .trim_end_matches('\0').trim().to_string();
                    break;
                }
            }
            if (tag == "4PWM") == board_4pwm {
                return Some(Led { dev, remap_gb: board_4pwm });
            }
        }
        // INFO 都没应答: 退回第一台
        fallback.and_then(|i| i.open_device(&api).ok())
            .map(|dev| Led { dev, remap_gb: board_4pwm })
    }

    /// 发命令并等 ACK (500ms); 失败不报错(静默).
    fn cmd(&self, cmd: u8, payload: &[u8]) {
        let f = frame(cmd, payload);
        if self.dev.write(&f).unwrap_or(0) != 64 {
            return;
        }
        let mut buf = [0u8; 64];
        let t = Instant::now();
        while t.elapsed() < Duration::from_millis(500) {
            match self.dev.read_timeout(&mut buf, 60) {
                Ok(0) | Err(_) => continue,
                Ok(_) if buf[0] == 0x55 => return,
                Ok(_) => continue,
            }
        }
    }

    fn drain(&self) {
        let mut buf = [0u8; 64];
        while self.dev.read_timeout(&mut buf, 1).unwrap_or(0) > 0 {}
    }

    fn set_strip(&self, pixels: u16, bright: u8) {
        self.cmd(0x10, &[pixels as u8, (pixels >> 8) as u8, bright]);
    }

    fn set_led(&self, mode: u8, param: u8, bright: u8, rgb: (u8, u8, u8)) {
        let (r, g, b) = if self.remap_gb { (rgb.0, rgb.2, rgb.1) } else { rgb };
        self.cmd(0x0E, &[mode, param, bright, r, g, b]);
    }

    fn set_rgbw(&self, rgbw: (u8, u8, u8, u8), bright: u8) {
        let (r, g, b) = if self.remap_gb { (rgbw.0, rgbw.2, rgbw.1) }
                        else { (rgbw.0, rgbw.1, rgbw.2) };
        self.cmd(0x15, &[r, g, b, rgbw.3, bright]);
    }

    fn set_channel(&self, ch: u8, level: u8, bright: u8) {
        let ch = if self.remap_gb && (ch == 1 || ch == 2) { 3 - ch } else { ch };
        self.cmd(0x16, &[ch, level, bright]);
    }

    fn set_fx(&self, mode: u8, speed: u8, hue: u8, bright: u8,
              rgbw: (u8, u8, u8, u8), rgb2: (u8, u8, u8, u8)) {
        let sw = |c: (u8, u8, u8, u8)| if self.remap_gb {
            (c.0, c.2, c.1, c.3)
        } else { c };
        let (r, g, b, w) = sw(rgbw);
        let (r2, g2, b2, _) = sw(rgb2);
        self.cmd(0x17, &[mode, speed, hue, bright, r, g, b, w, r2, g2, b2]);
    }

    /// 连续流单帧 (不 ACK): mode/param/br/rgb 经 0x0E, 供长灯效循环用
    fn stream_step(&self, mode: u8, param: u8, br: u8, rgb: (u8, u8, u8)) {
        let (r, g, b) = if self.remap_gb { (rgb.0, rgb.2, rgb.1) } else { rgb };
        let f = frame(0x0E, &[mode, param, br, r, g, b]);
        let _ = self.dev.write(&f);
    }
}

// ---------------------------------------------------------------- 配置

#[derive(Default)]
struct Cfg {
    enabled: bool,
    board: String,
    brightness: u32,
    pixels: Option<u32>,
    dedupe_sec: f64,
    idle_hold_sec: f64,
    last_state: String,
    last_ts: f64,
    map: std::collections::BTreeMap<String, String>,
}

fn board_default_map(board: &str) -> [(&str, &str); 5] {
    if board == "rgbw_4pwm" || board == "double_rgb" {
        [
            ("running", "fx BLINK 5 0 255 RED"),
            ("busy", "fx BLINK 5 0 255 RED"),
            ("waiting", "fx BLINK 40 0 200 CYAN"),
            ("idle", "fx BREATH 150 0 200 GREEN"),
            ("offline", "off"),
        ]
    } else {
        [
            ("running", "rainbow"),
            ("busy", "rainbow"),
            ("waiting", "mode BREATH CYAN 40"),
            ("idle", "mode BREATH GREEN 72 5"),
            ("offline", "off"),
        ]
    }
}

fn load_config() -> Cfg {
    let raw = std::fs::read_to_string(cfg_path()).ok()
        .and_then(|s| serde_json::from_str::<serde_json::Value>(&s).ok());
    let mut cfg = Cfg {
        enabled: true,
        board: "square_8_8".into(),
        brightness: 96,
        pixels: None,
        dedupe_sec: 2.0,
        idle_hold_sec: 600.0,
        last_state: String::new(),
        last_ts: 0.0,
        map: std::collections::BTreeMap::new(),
    };
    let user = raw.as_ref();
    cfg.enabled = user.and_then(|u| u.get("enabled")).and_then(|v| v.as_bool()).unwrap_or(true);
    cfg.board = user.and_then(|u| u.get("board")).and_then(|v| v.as_str())
        .unwrap_or("square_8_8").to_string();
    cfg.brightness = user.and_then(|u| u.get("brightness")).and_then(|v| v.as_u64())
        .unwrap_or(96) as u32;
    cfg.pixels = user.and_then(|u| u.get("pixels")).and_then(|v| v.as_u64()).map(|v| v as u32);
    cfg.dedupe_sec = user.and_then(|u| u.get("dedupe_sec")).and_then(|v| v.as_f64()).unwrap_or(2.0);
    cfg.idle_hold_sec = user.and_then(|u| u.get("idle_hold_sec")).and_then(|v| v.as_f64()).unwrap_or(600.0);
    cfg.last_state = user.and_then(|u| u.get("last_state")).and_then(|v| v.as_str())
        .unwrap_or("").to_string();
    cfg.last_ts = user.and_then(|u| u.get("last_ts")).and_then(|v| v.as_f64()).unwrap_or(0.0);
    // 映射 = 板级默认; 仅 map_board 与当前板级一致时才用用户自定义覆盖
    for (s, spec) in board_default_map(&cfg.board) {
        cfg.map.insert(s.into(), spec.into());
    }
    let map_board_ok = user.and_then(|u| u.get("map_board")).and_then(|v| v.as_str())
        == Some(cfg.board.as_str());
    if map_board_ok {
        if let Some(m) = user.and_then(|u| u.get("map")).and_then(|v| v.as_object()) {
            for (k, v) in m {
                if let Some(spec) = v.as_str() {
                    cfg.map.insert(k.clone(), spec.to_string());
                }
            }
        }
    }
    cfg
}

fn save_last(cfg: &Cfg) {
    if let Ok(mut v) = std::fs::read_to_string(cfg_path())
        .and_then(|s| Ok(serde_json::from_str::<serde_json::Value>(&s)?))
    {
        if let Some(o) = v.as_object_mut() {
            o.insert("last_state".into(), serde_json::json!(cfg.last_state));
            o.insert("last_ts".into(), serde_json::json!(cfg.last_ts as i64));
            let _ = std::fs::write(cfg_path(), serde_json::to_string_pretty(&v).unwrap_or_default());
        }
    }
}

fn now_secs() -> f64 {
    SystemTime::now().duration_since(UNIX_EPOCH)
        .map(|d| d.as_secs_f64()).unwrap_or(0.0)
}

// ---------------------------------------------------------------- 长灯效进程管理

fn read_effect() -> (u32, String) {
    std::fs::read_to_string(pid_path()).ok()
        .and_then(|s| serde_json::from_str::<serde_json::Value>(&s).ok())
        .map(|v| (
            v.get("pid").and_then(|p| p.as_u64()).unwrap_or(0) as u32,
            v.get("state").and_then(|s| s.as_str()).unwrap_or("").to_string(),
        ))
        .unwrap_or((0, String::new()))
}

fn pid_alive(pid: u32) -> bool {
    if pid == 0 { return false; }
    unsafe {
        use windows_sys::Win32::System::Threading::{
            OpenProcess, GetExitCodeProcess, PROCESS_QUERY_LIMITED_INFORMATION,
        };
        use windows_sys::Win32::Foundation::CloseHandle;
        let h = OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, 0, pid);
        if h == 0 { return false; }
        let mut code: u32 = 0;
        let ok = GetExitCodeProcess(h, &mut code) != 0;
        CloseHandle(h);
        ok && code == 259 // STILL_ACTIVE
    }
}

fn kill_stale_effect() {
    let (pid, _st) = read_effect();
    if pid == 0 { return; }
    if pid_alive(pid) {
        unsafe {
            use windows_sys::Win32::System::Threading::{
                OpenProcess, TerminateProcess, PROCESS_TERMINATE,
            };
            use windows_sys::Win32::Foundation::CloseHandle;
            let h = OpenProcess(PROCESS_TERMINATE, 0, pid);
            if h != 0 {
                TerminateProcess(h, 0);
                CloseHandle(h);
            }
        }
    }
    let _ = std::fs::remove_file(pid_path());
}

fn spawn_self_detached(args: &[String]) -> Option<u32> {
    let exe = std::env::current_exe().ok()?;
    let mut cmd = Command::new(exe);
    cmd.args(args)
        .stdin(Stdio::null()).stdout(Stdio::null()).stderr(Stdio::null());
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        const DETACHED_PROCESS: u32 = 0x0000_0008;
        const CREATE_NO_WINDOW: u32 = 0x0800_0000;
        cmd.creation_flags(DETACHED_PROCESS | CREATE_NO_WINDOW);
    }
    cmd.spawn().ok().map(|c| c.id())
}

// ---------------------------------------------------------------- 状态映射执行

fn normalize_state(s: &str) -> String {
    let low = s.trim().to_lowercase();
    for (a, b) in ALIAS.iter() {
        if *a == low { return (*b).into(); }
    }
    low
}

fn state_from_event(agent: &str, event: &str) -> Option<String> {
    let table: &[(&str, &str)] = if agent.eq_ignore_ascii_case("codex")
    { &CODEX_EVENTS } else { &WB_EVENTS };
    table.iter().find(|(e, _)| *e == event).map(|(_, s)| (*s).into())
}

/// tokens: 已空格切分的灯效串. 返回 (ok, 说明).
fn exec_tokens(tokens: &[String], cfg: &Cfg, state: &str) -> (bool, String) {
    let first = tokens.first().map(|s| s.to_lowercase()).unwrap_or_default();
    let board_4pwm = cfg.board == "rgbw_4pwm" || cfg.board == "double_rgb";
    let pixels = cfg.pixels.unwrap_or(if board_4pwm { 4 } else { 64 });

    // 长灯效: 交给本 exe 的 run-long 子命令 (自分离进程)
    if first == "rainbow" || first == "rainbow_breath" {
        let (pid, pid_state) = read_effect();
        if pid != 0 && pid_alive(pid) && pid_state == state {
            return (true, format!("{} 后台灯效(PID {})运行中, 跳过", state, pid));
        }
        kill_stale_effect();
        let mut args = vec![
            "run-long".into(), first.clone(),
            "--board".into(), cfg.board.clone(),
            "--bright".into(), cfg.brightness.to_string(),
            "--duration".into(), "0".into(),
        ];
        let mut i = 1;
        while i + 1 < tokens.len() + 1 && i < tokens.len() {
            match tokens[i].as_str() {
                "--speed" | "--period" | "--grade" | "--fade" => {
                    if i + 1 < tokens.len() {
                        args.push(tokens[i].clone());
                        args.push(tokens[i + 1].clone());
                        i += 2;
                        continue;
                    }
                }
                _ => {}
            }
            i += 1;
        }
        if let Some(flags) = cfg.pixels {
            args.push("--pixels".into());
            args.push(flags.to_string());
        }
        match spawn_self_detached(&args) {
            Some(pid) => {
                let _ = std::fs::create_dir_all(cfg_dir());
                let _ = std::fs::write(pid_path(),
                    serde_json::json!({"pid": pid, "state": state}).to_string());
                (true, format!("后台进程 PID={}", pid))
            }
            None => (false, "长时灯效后台进程启动失败".into()),
        }
    } else if tokens.is_empty() || first == "off" {
        kill_stale_effect();
        match Led::open(board_4pwm) {
            Some(led) => { led.set_led(MODE_OFF, 0, 0, (0, 0, 0)); (true, "已熄灯".into()) }
            None => (false, "未找到 HID 设备".into()),
        }
    } else {
        kill_stale_effect();
        let led = match Led::open(board_4pwm) {
            Some(l) => l,
            None => return (false, "未找到 HID 设备".into()),
        };
        let res: (bool, String) = match first.as_str() {
            "mode" => {
                let name = tokens.get(1).map(|s| s.to_uppercase()).unwrap_or_default();
                let mode: Option<u8> = match name.as_str() {
                    "OFF" => Some(MODE_OFF), "SINGLE" => Some(MODE_SINGLE),
                    "CHASE" => Some(2), "BREATH" => Some(MODE_BREATH),
                    "AUTO" => Some(4), "PIXELS" => Some(5), "RAINBOW" => Some(6),
                    "COLOR_WIPE" => Some(7), "SCAN" => Some(8), "PATTERN" => Some(9),
                    "RAMP" => Some(10), _ => None,
                };
                match mode {
                    Some(m) => {
                        let color = tokens.get(2).and_then(|s| parse_color(s))
                            .unwrap_or((255, 255, 255));
                        let bright = tokens.get(3).and_then(|s| s.parse().ok())
                            .unwrap_or(cfg.brightness) as u8;
                        let grade = tokens.get(4).and_then(|s| s.parse().ok())
                            .unwrap_or(0u8);
                        led.set_strip(pixels as u16, bright);
                        led.set_led(m, grade, bright, color);
                        (true, format!("mode {} bright={} grade={}", name, bright, grade))
                    }
                    None => (false, format!("未知模式: {}", name)),
                }
            }
            "rgbw" => {
                if !board_4pwm {
                    return (false, "rgbw 仅 4PWM 板级支持".into());
                }
                let parts: Vec<u8> = tokens.get(1)
                    .map(|s| s.split(',').filter_map(|x| x.trim().parse().ok()).collect())
                    .unwrap_or_default();
                if parts.len() != 4 {
                    return (false, "rgbw 用法: rgbw R,G,B,W [亮度]".into());
                }
                let bright = tokens.get(2).and_then(|s| s.parse().ok())
                    .unwrap_or(cfg.brightness) as u8;
                led.set_rgbw((parts[0], parts[1], parts[2], parts[3]), bright);
                (true, format!("rgbw {} bright={}", tokens[1], bright))
            }
            "channel" => {
                if !board_4pwm {
                    return (false, "channel 仅 4PWM 板级支持".into());
                }
                let ch = tokens.get(1).and_then(|s| s.parse().ok());
                let level = tokens.get(2).and_then(|s| s.parse().ok());
                match (ch, level) {
                    (Some(c), Some(l)) => {
                        let bright = tokens.get(3).and_then(|s| s.parse().ok())
                            .unwrap_or(255u8);
                        led.set_channel(c, l, bright);
                        (true, format!("channel {} level={}", c, l))
                    }
                    _ => (false, "channel 用法: channel <0..3|RGBW> <级别> [亮度]".into()),
                }
            }
            "fx" => {
                if !board_4pwm {
                    return (false, "fx 仅 4PWM 板级支持".into());
                }
                let name = tokens.get(1).map(|s| s.to_uppercase()).unwrap_or_default();
                let fx = FX_MODES.iter().find(|(n, _)| *n == name).map(|(_, m)| *m);
                match fx {
                    Some(m) => {
                        let speed = tokens.get(2).and_then(|s| s.parse().ok()).unwrap_or(0u8);
                        let hue = tokens.get(3).and_then(|s| s.parse().ok()).unwrap_or(0u8);
                        let bright = tokens.get(4).and_then(|s| s.parse().ok())
                            .unwrap_or(cfg.brightness) as u8;
                        let rgb = tokens.get(5).and_then(|s| parse_color(s))
                            .unwrap_or((255, 0, 0));
                        let rgb2 = tokens.get(6).and_then(|s| parse_color(s))
                            .unwrap_or((0, 0, 0));
                        led.set_fx(m, speed, hue, bright,
                                   (rgb.0, rgb.1, rgb.2, 0),
                                   (rgb2.0, rgb2.1, rgb2.2, 0));
                        (true, format!("fx {} speed={} bright={}", name, speed, bright))
                    }
                    None => (false, format!("未知 FX: {}", name)),
                }
            }
            other => (false, format!("hook 原生模式不支持命令: {} (改用 Python hook)", other)),
        };
        res
    }
}

fn apply_state(state_in: &str, force: bool) -> i32 {
    let cfg = load_config();
    let state = normalize_state(state_in);
    if !["running", "busy", "waiting", "idle", "offline"].contains(&state.as_str()) {
        log(&format!("未知状态: {}", state));
        return 0;
    }
    if !cfg.enabled {
        return 0;
    }
    // dedupe: 同状态窗口内重复触发跳过 (force=手动测试时不 dedupe)
    if !force && state == cfg.last_state
        && now_secs() - cfg.last_ts < cfg.dedupe_sec
    {
        return 0;
    }
    // idle_hold: 手动灯效保持窗口内 idle 不覆盖
    if state == "idle" && !force {
        if let Ok(h) = std::fs::read_to_string(hold_path()) {
            if let Ok(v) = serde_json::from_str::<serde_json::Value>(&h) {
                let ts = v.get("ts").and_then(|t| t.as_f64()).unwrap_or(0.0);
                if ts > 0.0 && cfg.idle_hold_sec - (now_secs() - ts) > 0.0 {
                    return 0;
                }
            }
        }
    }

    let spec = cfg.map.get(&state).cloned().unwrap_or_default();
    let tokens: Vec<String> = spec.split_whitespace().map(|s| s.to_string()).collect();
    let (ok, msg) = exec_tokens(&tokens, &cfg, &state);

    if ok && state != "idle" {
        let _ = std::fs::remove_file(hold_path()); // 高优先级状态解除手动保持
    }
    log(&format!("{} -> [{}] {} | {}", state, spec, msg, if ok { "ok" } else { "FAIL" }));
    let mut cfg = cfg;
    cfg.last_state = state.clone();
    cfg.last_ts = now_secs();
    save_last(&cfg);
    0
}

// ---------------------------------------------------------------- 长灯效循环

struct LongArgs {
    board: String,
    bright: u32,
    duration: f64,
    step_ms: u64,
    period_ms: f64,
    grade: u8,
    fade_ms: u64,
    pixels: Option<u32>,
}

fn parse_long_args() -> LongArgs {
    let a: Vec<String> = std::env::args().collect();
    let mut g = LongArgs {
        board: "square_8_8".into(),
        bright: 96, duration: 8.0, step_ms: 80, period_ms: 2600.0,
        grade: 1, fade_ms: 600, pixels: None,
    };
    let mut i = 0;
    while i < a.len() {
        let val = || a.get(i + 1).cloned();
        match a[i].as_str() {
            "--board" => { if let Some(v) = val() { g.board = v; } i += 2; }
            "--bright" => { if let Some(v) = val().and_then(|s| s.parse().ok()) { g.bright = v; } i += 2; }
            "--duration" => { if let Some(v) = val().and_then(|s| s.parse().ok()) { g.duration = v; } i += 2; }
            "--speed" => { if let Some(v) = val().and_then(|s| s.parse().ok()) { g.step_ms = v; } i += 2; }
            "--period" => { if let Some(v) = val().and_then(|s| s.parse().ok()) { g.period_ms = v; } i += 2; }
            "--grade" => { if let Some(v) = val().and_then(|s| s.parse().ok()) { g.grade = v; } i += 2; }
            "--fade" => { if let Some(v) = val().and_then(|s| s.parse().ok()) { g.fade_ms = v; } i += 2; }
            "--pixels" => { if let Some(v) = val().and_then(|s| s.parse().ok()) { g.pixels = Some(v); } i += 2; }
            _ => i += 1,
        }
    }
    g
}

/// 通用循环体: 每步回调(led, elapsed, n), 返回时 drain. duration<=0 无限.
fn long_loop(led: &Led, g: &LongArgs, mut step: impl FnMut(&Led, f64, u64)) {
    let t0 = Instant::now();
    let mut n: u64 = 0;
    loop {
        let el = t0.elapsed().as_secs_f64();
        if g.duration > 0.0 && el >= g.duration {
            break;
        }
        step(led, el, n);
        n += 1;
        if n % 16 == 0 { led.drain(); }
        std::thread::sleep(Duration::from_millis(g.step_ms.max(1)));
    }
    led.set_led(MODE_OFF, 0, 0, (0, 0, 0));
}

fn run_long(kind: &str) -> i32 {
    let g = parse_long_args();
    let board_4pwm = g.board == "rgbw_4pwm" || g.board == "double_rgb";
    let led = match Led::open(board_4pwm) {
        Some(l) => l,
        None => {
            log("run-long: 未找到 HID 设备");
            return 0;
        }
    };
    let bright = g.bright as f64;
    match kind {
        "rainbow" => {
            let grid = !board_4pwm;
            let pixels = g.pixels.unwrap_or(if grid { 64 } else { 4 });
            let path = if grid && pixels == 64 { path_8x8() } else { (0..pixels as u8).collect() };
            let g2 = g;
            long_loop(&led, &g2, |led, el, n| {
                let idx = path[(n % path.len() as u64) as usize];
                let h = (el / (g2.period_ms / 1000.0) * 360.0) % 360.0;
                let rgb = hsv_to_rgb(h);
                let f = if g2.fade_ms > 0 {
                    (el / (g2.fade_ms as f64 / 1000.0)).min(1.0)
                } else { 1.0 };
                led.stream_step(MODE_SINGLE, idx, (bright * f) as u8, rgb);
            });
        }
        "rainbow_breath" => {
            let mut g2 = g;
            if g2.step_ms == 80 { g2.step_ms = 30; } // 默认 30ms 与固件刷新同拍
            long_loop(&led, &g2, |led, el, _n| {
                let h = (el / (g2.period_ms / 1000.0) * 360.0) % 360.0;
                let rgb = hsv_to_rgb(h);
                let f = if g2.fade_ms > 0 {
                    (el / (g2.fade_ms as f64 / 1000.0)).min(1.0)
                } else { 1.0 };
                led.stream_step(MODE_BREATH, g2.grade, (bright * f) as u8, rgb);
            });
        }
        _ => {}
    }
    0
}

// ---------------------------------------------------------------- 入口

/// GUI 子系统下句柄为 NULL 时, 把 stdio 指到 NUL, 防 println 失败 panic.
fn fix_stdio() {
    unsafe {
        use windows_sys::Win32::System::Console::{
            GetStdHandle, SetStdHandle, STD_OUTPUT_HANDLE, STD_ERROR_HANDLE,
        };
        for std_id in [STD_OUTPUT_HANDLE, STD_ERROR_HANDLE] {
            let h = GetStdHandle(std_id);
            if h == 0 || h == -1 {
                if let Ok(f) = std::fs::OpenOptions::new()
                    .read(true).write(true).open("NUL")
                {
                    SetStdHandle(std_id, std::os::windows::io::AsRawHandle::as_raw_handle(&f)
                        as isize);
                }
            }
        }
    }
}

fn main() {
    fix_stdio();
    std::panic::set_hook(Box::new(|info| {
        log(&format!("panic: {}", info));
    }));
    let rc = std::panic::catch_unwind(real_main).unwrap_or(0);
    std::process::exit(rc);
}

fn real_main() -> i32 {
    let args: Vec<String> = std::env::args().skip(1).collect();
    if args.is_empty() {
        say("agent-pixel-hook: 需要子命令 (hook | state | probe | run-long | version)");
        return 0;
    }
    match args[0].as_str() {
        "--version" | "version" => {
            say(concat!("agent-pixel-hook ", env!("CARGO_PKG_VERSION")));
            0
        }
        "probe" => {
            match hidapi::HidApi::new() {
                Ok(api) => {
                    for info in api.device_list() {
                        if info.vendor_id() != VID || info.product_id() != PID
                            || info.interface_number() != 0
                        {
                            continue;
                        }
                        if let Ok(dev) = info.open_device(&api) {
                            let _ = dev.write(&frame(0x0B, &[]));
                            let mut buf = [0u8; 64];
                            let deadline = Instant::now() + Duration::from_millis(400);
                            let mut got = false;
                            while Instant::now() < deadline {
                                if dev.read_timeout(&mut buf, 80).unwrap_or(0) > 0
                                    && buf[0] == 0x55
                                {
                                    got = true;
                                    break;
                                }
                            }
                            if got {
                                let board = String::from_utf8_lossy(&buf[15..19])
                                    .trim_end_matches('\0').trim().to_string();
                                say(&format!("板型={} major={}.{}", board, buf[9], buf[10]));
                            } else {
                                say("INFO 无应答");
                            }
                        }
                    }
                }
                Err(e) => say(&format!("hidapi 初始化失败: {}", e)),
            }
            0
        }
        "hook" => {
            // --agent X --event E [--state S]; stdin JSON 不读(父进程写完即关)
            let mut agent = "workbuddy".to_string();
            let mut event = String::new();
            let mut state: Option<String> = None;
            let mut i = 1;
            while i + 1 < args.len() + 1 && i < args.len() {
                match args[i].as_str() {
                    "--agent" => { if let Some(v) = args.get(i + 1) { agent = v.clone(); } i += 2; }
                    "--event" => { if let Some(v) = args.get(i + 1) { event = v.clone(); } i += 2; }
                    "--state" => { if let Some(v) = args.get(i + 1) { state = Some(v.clone()); } i += 2; }
                    _ => i += 1,
                }
            }
            let st = state.or_else(|| state_from_event(&agent, &event));
            match st {
                Some(s) => apply_state(&s, false),
                None => {
                    log(&format!("hook: 无法映射事件 agent={} event={}", agent, event));
                    0
                }
            }
        }
        "state" => {
            // 手动测试: agent-pixel-hook state <状态> [--force]
            let st = args.get(1).cloned().unwrap_or_default();
            let force = args.iter().any(|a| a == "--force");
            apply_state(&st, force)
        }
        "run-long" => {
            let kind = args.get(1).cloned().unwrap_or_default();
            run_long(&kind)
        }
        _ => 0,
    }
}

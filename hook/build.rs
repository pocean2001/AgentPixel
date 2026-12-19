fn main() {
    // GUI 子系统: 无控制台继承时 Windows 不新建黑框.
    // gnu 工具链用 -Wl,--subsystem,windows; msvc 用 /SUBSYSTEM:WINDOWS.
    let env = std::env::var("CARGO_CFG_TARGET_ENV").unwrap_or_default();
    if env == "msvc" {
        println!("cargo:rustc-link-arg-bins=/SUBSYSTEM:WINDOWS");
    } else {
        println!("cargo:rustc-link-arg-bins=-Wl,--subsystem,windows");
    }
}

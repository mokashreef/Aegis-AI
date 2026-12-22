use std::env;
use std::fs;
use std::path::PathBuf;

fn main() {
    ensure_sidecar_placeholder_for_debug();
    tauri_build::build()
}

/// `tauri.conf.json` declares `binaries/aegis-core` as an `externalBin`, and
/// tauri-build refuses to compile when the per-target file is missing. The
/// real sidecar is a PyInstaller binary built natively per OS (release
/// workflow / `scripts/build_sidecar.py`) and is gitignored, so a fresh
/// checkout — CI `cargo check`/`clippy`, local dev — has no such file.
///
/// For debug-profile builds only, drop a clearly-marked placeholder so the
/// shell compiles. Release-profile builds get no placeholder: bundling
/// without the real core must fail loudly instead of shipping an empty
/// sidecar. The release workflow builds the sidecar before `tauri build`,
/// so the real binary is already in place and is never overwritten here.
fn ensure_sidecar_placeholder_for_debug() {
    if env::var("PROFILE").as_deref() != Ok("debug") {
        return;
    }
    let Ok(target) = env::var("TARGET") else {
        return;
    };
    let exe = if target.contains("windows") {
        ".exe"
    } else {
        ""
    };
    let manifest_dir = PathBuf::from(env::var("CARGO_MANIFEST_DIR").unwrap_or_default());
    let sidecar = manifest_dir
        .join("binaries")
        .join(format!("aegis-core-{target}{exe}"));
    println!("cargo:rerun-if-changed={}", sidecar.display());
    if sidecar.is_file() {
        return;
    }
    if let Some(parent) = sidecar.parent() {
        let _ = fs::create_dir_all(parent);
    }
    let placeholder = "Aegis AI placeholder sidecar (debug build only).\n\
        Build the real Python core with: python scripts/build_sidecar.py\n";
    if fs::write(&sidecar, placeholder).is_ok() {
        println!(
            "cargo:warning=aegis-core sidecar missing; wrote debug placeholder at {} \
             (release bundles require the real sidecar from scripts/build_sidecar.py)",
            sidecar.display()
        );
    }
}

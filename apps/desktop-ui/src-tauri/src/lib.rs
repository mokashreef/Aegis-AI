//! Aegis AI desktop shell (Tauri 2) — Windows / macOS / Linux.
//!
//! The shell owns everything native: the overlay window, system tray,
//! Alt+Space global shortcut, single-instance behaviour, and supervision of
//! the Python core (`aegis-core` sidecar in release bundles,
//! `python -m aegis_core` in development). The React HUD talks to the core
//! over http://127.0.0.1:8420 exactly as it did under the legacy Windows
//! pywebview shell, so no frontend behaviour changes per OS.
//!
//! By Mohammad Abu Kashreef — Code Elta6ur (كود التطور). Apache-2.0.

use std::io::{Read, Write};
use std::net::TcpStream;
use std::path::PathBuf;
use std::process::{Child, Command, Stdio};
use std::sync::{Arc, Mutex};
use std::thread;
use std::time::{Duration, Instant};

use tauri::menu::{Menu, MenuItem, PredefinedMenuItem};
use tauri::tray::{MouseButton, MouseButtonState, TrayIconBuilder, TrayIconEvent};
use tauri::{AppHandle, Manager, RunEvent, State, WindowEvent};
use tauri_plugin_global_shortcut::{Code, GlobalShortcutExt, Modifiers, Shortcut, ShortcutState};

const DEFAULT_CORE_PORT: u16 = 8420;
const MAX_CORE_RESTARTS: u32 = 3;

fn core_port() -> u16 {
    std::env::var("AEGIS_PORT")
        .ok()
        .and_then(|value| value.parse().ok())
        .unwrap_or(DEFAULT_CORE_PORT)
}

/// Minimal HTTP health probe — avoids pulling an HTTP client into the shell.
fn core_healthy(port: u16) -> bool {
    let addr = match format!("127.0.0.1:{port}").parse() {
        Ok(addr) => addr,
        Err(_) => return false,
    };
    let mut stream = match TcpStream::connect_timeout(&addr, Duration::from_millis(300)) {
        Ok(stream) => stream,
        Err(_) => return false,
    };
    let _ = stream.set_read_timeout(Some(Duration::from_millis(500)));
    let request = "GET /api/health HTTP/1.1\r\nHost: 127.0.0.1\r\nConnection: close\r\n\r\n";
    if stream.write_all(request.as_bytes()).is_err() {
        return false;
    }
    let mut buf = [0u8; 512];
    match stream.read(&mut buf) {
        Ok(n) => String::from_utf8_lossy(&buf[..n]).contains(" 200"),
        Err(_) => false,
    }
}

/// Version reported by an already-running core, if any. A stale core from a
/// previous install must never be adopted silently: it keeps old behaviour
/// (console windows, broken routing) behind a new UI.
fn core_version(port: u16) -> Option<String> {
    let addr = format!("127.0.0.1:{port}").parse().ok()?;
    let mut stream = TcpStream::connect_timeout(&addr, Duration::from_millis(300)).ok()?;
    let _ = stream.set_read_timeout(Some(Duration::from_millis(500)));
    let request = "GET /api/health HTTP/1.1\r\nHost: 127.0.0.1\r\nConnection: close\r\n\r\n";
    stream.write_all(request.as_bytes()).ok()?;
    let mut body = String::new();
    stream.read_to_string(&mut body).ok()?;
    let marker = "\"version\":\"";
    let start = body.find(marker)? + marker.len();
    let end = body[start..].find('"')? + start;
    Some(body[start..end].to_string())
}

#[derive(Default)]
struct CoreState {
    child: Option<Child>,
    /// A healthy core was already running; we did not spawn it and must
    /// never kill it.
    adopted: bool,
    restarts: u32,
    stopping: bool,
    last_error: Option<String>,
}

type SharedCore = Arc<Mutex<CoreState>>;

#[derive(serde::Serialize)]
struct CoreStatus {
    healthy: bool,
    managed: bool,
    adopted: bool,
    restarts: u32,
    last_error: Option<String>,
    port: u16,
}

/// Resolve how to launch the Python core, in priority order:
/// 1. `AEGIS_CORE_BIN` override (packagers / power users).
/// 2. Bundled `aegis-core` sidecar next to the shell executable
///    (Tauri `externalBin` placement on every OS).
/// 3. Development fallback: `python -m aegis_core` from this checkout.
fn core_command(app: &AppHandle) -> Option<Command> {
    let mut command;
    if let Ok(bin) = std::env::var("AEGIS_CORE_BIN") {
        if !bin.trim().is_empty() {
            command = Command::new(bin);
            configure_core_env(app, &mut command);
            return Some(command);
        }
    }

    if let Ok(exe) = std::env::current_exe() {
        if let Some(dir) = exe.parent() {
            let sidecar = dir.join(if cfg!(windows) {
                "aegis-core.exe"
            } else {
                "aegis-core"
            });
            if sidecar.is_file() {
                command = Command::new(sidecar);
                configure_core_env(app, &mut command);
                return Some(command);
            }
        }
    }

    #[cfg(debug_assertions)]
    {
        // apps/desktop-ui/src-tauri -> repo root is three levels up.
        let manifest_dir = PathBuf::from(env!("CARGO_MANIFEST_DIR"));
        if let Some(repo_root) = manifest_dir.ancestors().nth(3) {
            let backend = repo_root.join("backend");
            if backend.join("aegis_core").is_dir() {
                let python = std::env::var("AEGIS_PYTHON").unwrap_or_else(|_| {
                    if cfg!(windows) {
                        "python".to_string()
                    } else {
                        "python3".to_string()
                    }
                });
                command = Command::new(python);
                command
                    .args(["-m", "aegis_core"])
                    .current_dir(repo_root)
                    .env("PYTHONPATH", &backend);
                configure_core_env(app, &mut command);
                return Some(command);
            }
        }
    }

    None
}

fn configure_core_env(app: &AppHandle, command: &mut Command) {
    // The core must write to per-user app data, never the install directory.
    if let Ok(data_dir) = app.path().app_data_dir() {
        let _ = std::fs::create_dir_all(&data_dir);
        command.env("AEGIS_STORAGE_DIR", &data_dir);
    }
    command
        .env("AEGIS_PORT", core_port().to_string())
        // The core watches this pid and exits if the shell dies without a
        // clean quit (SIGTERM/crash), instead of staying orphaned on the
        // port forever.
        .env("AEGIS_PARENT_PID", std::process::id().to_string())
        .stdin(Stdio::null());
    // Never inherit stdio: the shell is a GUI app with no console, and a
    // console-subsystem core inheriting invalid handles made Windows
    // allocate terminal windows on every core start/restart. Log to a
    // file in app data instead (null if that is unavailable).
    let log_file = app.path().app_data_dir().ok().and_then(|data_dir| {
        let log_dir = data_dir.join("logs");
        std::fs::create_dir_all(&log_dir).ok()?;
        std::fs::OpenOptions::new()
            .create(true)
            .append(true)
            .open(log_dir.join("core.log"))
            .ok()
    });
    match log_file {
        Some(file) => {
            if let Ok(stderr_file) = file.try_clone() {
                command.stdout(file).stderr(stderr_file);
            } else {
                command.stdout(file).stderr(Stdio::null());
            }
        }
        None => {
            command.stdout(Stdio::null()).stderr(Stdio::null());
        }
    }
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        const CREATE_NO_WINDOW: u32 = 0x0800_0000;
        command.creation_flags(CREATE_NO_WINDOW);
    }
}

/// Kill a stale aegis-core from a previous install that owns the port.
/// Returning with a mismatch error left the UI hanging forever on
/// "core not connected" (Mohammad, v1.4.0): replace it instead.
fn kill_stale_core() {
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        const CREATE_NO_WINDOW: u32 = 0x0800_0000;
        let _ = Command::new("taskkill")
            .args(["/F", "/IM", "aegis-core.exe"])
            .stdin(Stdio::null())
            .stdout(Stdio::null())
            .stderr(Stdio::null())
            .creation_flags(CREATE_NO_WINDOW)
            .status();
    }
    #[cfg(not(windows))]
    {
        let _ = Command::new("pkill")
            .args(["-f", "aegis-core"])
            .stdin(Stdio::null())
            .stdout(Stdio::null())
            .stderr(Stdio::null())
            .status();
    }
    thread::sleep(Duration::from_millis(800));
}

/// Spawn the core if needed and wait (bounded) for its health endpoint.
fn ensure_core_running(app: &AppHandle, shared: &SharedCore) {
    let port = core_port();
    if core_healthy(port) {
        let running = core_version(port);
        if running.as_deref() == Some(env!("CARGO_PKG_VERSION")) {
            let mut state = shared.lock().expect("core state poisoned");
            if state.child.is_none() {
                state.adopted = true;
            }
            state.last_error = None;
            return;
        }
        eprintln!(
            "[aegis] stale core {} on port {port}; replacing with {}",
            running.as_deref().unwrap_or("unknown"),
            env!("CARGO_PKG_VERSION")
        );
        kill_stale_core();
        if core_healthy(port) {
            let mut state = shared.lock().expect("core state poisoned");
            state.last_error = Some(format!(
                "old Aegis core {} still owns port {port}; close it from Task Manager",
                running.as_deref().unwrap_or("unknown")
            ));
            return;
        }
    }

    let Some(mut command) = core_command(app) else {
        let mut state = shared.lock().expect("core state poisoned");
        state.last_error = Some(
            "aegis-core sidecar not found next to the app; set AEGIS_CORE_BIN or reinstall."
                .to_string(),
        );
        eprintln!(
            "[aegis] {}",
            state.last_error.as_deref().unwrap_or_default()
        );
        return;
    };

    match command.spawn() {
        Ok(child) => {
            eprintln!("[aegis] core started (pid {})", child.id());
            {
                let mut state = shared.lock().expect("core state poisoned");
                state.child = Some(child);
                state.adopted = false;
                state.last_error = None;
            }
            let deadline = Instant::now() + Duration::from_secs(60);
            while Instant::now() < deadline {
                if core_healthy(port) {
                    eprintln!("[aegis] core healthy on 127.0.0.1:{port}");
                    return;
                }
                thread::sleep(Duration::from_millis(250));
            }
            let mut state = shared.lock().expect("core state poisoned");
            state.last_error = Some("core did not become healthy within 60s".to_string());
        }
        Err(error) => {
            let mut state = shared.lock().expect("core state poisoned");
            state.last_error = Some(format!("failed to spawn core: {error}"));
            eprintln!(
                "[aegis] {}",
                state.last_error.as_deref().unwrap_or_default()
            );
        }
    }
}

/// Background supervisor: start the core, restart it a bounded number of
/// times if it dies, and never touch an adopted (externally started) core.
fn supervise_core(app: AppHandle, shared: SharedCore) {
    ensure_core_running(&app, &shared);
    loop {
        thread::sleep(Duration::from_secs(2));
        let mut restart = false;
        {
            let mut state = shared.lock().expect("core state poisoned");
            if state.stopping {
                return;
            }
            if let Some(child) = state.child.as_mut() {
                match child.try_wait() {
                    Ok(Some(status)) => {
                        eprintln!("[aegis] core exited with {status}");
                        state.child = None;
                        if state.restarts < MAX_CORE_RESTARTS {
                            state.restarts += 1;
                            restart = true;
                        } else {
                            state.last_error =
                                Some("core exited repeatedly; restart limit reached".to_string());
                        }
                    }
                    Ok(None) => {}
                    Err(error) => {
                        state.last_error = Some(format!("core wait failed: {error}"));
                        state.child = None;
                    }
                }
            } else if state.child.is_none() && !core_healthy(core_port()) {
                // Nothing running (spawn failure, stale-core mismatch, or an
                // adopted core that went away): keep retrying instead of
                // leaving the UI on "core not connected" forever.
                state.adopted = false;
                restart = true;
            } else if state.child.is_some() && core_healthy(core_port()) {
                state.last_error = None;
            }
        }
        if restart {
            thread::sleep(Duration::from_secs(1));
            ensure_core_running(&app, &shared);
        }
    }
}

fn shutdown_core(shared: &SharedCore) {
    let mut state = shared.lock().expect("core state poisoned");
    state.stopping = true;
    if let Some(mut child) = state.child.take() {
        let _ = child.kill();
        let _ = child.wait();
        eprintln!("[aegis] core stopped");
    }
}

fn show_overlay(app: &AppHandle) {
    if let Some(window) = app.get_webview_window("main") {
        let _ = window.show();
        let _ = window.set_focus();
    }
}

fn hide_overlay(app: &AppHandle) {
    if let Some(window) = app.get_webview_window("main") {
        let _ = window.hide();
    }
}

fn toggle_overlay(app: &AppHandle) {
    if let Some(window) = app.get_webview_window("main") {
        if window.is_visible().unwrap_or(false) {
            let _ = window.hide();
        } else {
            let _ = window.show();
            let _ = window.set_focus();
        }
    }
}

#[tauri::command]
fn show_overlay_command(app: AppHandle) {
    show_overlay(&app);
}

#[tauri::command]
fn hide_overlay_command(app: AppHandle) {
    hide_overlay(&app);
}

#[tauri::command]
fn toggle_overlay_command(app: AppHandle) {
    toggle_overlay(&app);
}

/// Always-on-top is the user's choice only: the window starts as a normal
/// window and this command is the single place that pins it.
#[tauri::command]
fn set_always_on_top(app: AppHandle, enabled: bool) -> bool {
    if let Some(window) = app.get_webview_window("main") {
        if window.set_always_on_top(enabled).is_ok() {
            return enabled;
        }
    }
    false
}

#[tauri::command]
fn minimize_overlay_command(app: AppHandle) {
    if let Some(window) = app.get_webview_window("main") {
        let _ = window.minimize();
    }
}

#[tauri::command]
fn core_status(shared: State<'_, SharedCore>) -> CoreStatus {
    let state = shared.lock().expect("core state poisoned");
    CoreStatus {
        healthy: core_healthy(core_port()),
        managed: state.child.is_some(),
        adopted: state.adopted,
        restarts: state.restarts,
        last_error: state.last_error.clone(),
        port: core_port(),
    }
}

#[tauri::command]
fn restart_core(app: AppHandle, shared: State<'_, SharedCore>) {
    {
        let mut state = shared.lock().expect("core state poisoned");
        state.restarts = 0;
        state.adopted = false;
        if let Some(mut child) = state.child.take() {
            let _ = child.kill();
            let _ = child.wait();
        }
    }
    let shared = Arc::clone(&shared);
    thread::spawn(move || ensure_core_running(&app, &shared));
}

fn build_tray(app: &AppHandle) -> tauri::Result<()> {
    let show = MenuItem::with_id(app, "show", "Show Aegis AI (Alt+Space)", true, None::<&str>)?;
    let restart = MenuItem::with_id(app, "restart-core", "Restart core", true, None::<&str>)?;
    let separator = PredefinedMenuItem::separator(app)?;
    let quit = MenuItem::with_id(app, "quit", "Quit Aegis AI", true, None::<&str>)?;
    let menu = Menu::with_items(app, &[&show, &restart, &separator, &quit])?;

    let mut builder = TrayIconBuilder::with_id("main")
        .tooltip("Aegis AI — Code Elta6ur")
        .menu(&menu)
        .show_menu_on_left_click(false)
        .on_menu_event(|app, event| match event.id.as_ref() {
            "show" => show_overlay(app),
            "restart-core" => {
                let shared = app.state::<SharedCore>();
                restart_core(app.clone(), shared);
            }
            "quit" => app.exit(0),
            _ => {}
        })
        .on_tray_icon_event(|tray, event| {
            if let TrayIconEvent::Click {
                button: MouseButton::Left,
                button_state: MouseButtonState::Up,
                ..
            } = event
            {
                toggle_overlay(tray.app_handle());
            }
        });
    if let Some(icon) = app.default_window_icon() {
        builder = builder.icon(icon.clone());
    }
    builder.build(app)?;
    Ok(())
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    let shared: SharedCore = Arc::new(Mutex::new(CoreState::default()));
    let shortcut = Shortcut::new(Some(Modifiers::ALT), Code::Space);

    let app = tauri::Builder::default()
        // Single-instance must be registered first; a second launch just
        // summons the running overlay.
        .plugin(tauri_plugin_single_instance::init(|app, _args, _cwd| {
            show_overlay(app);
        }))
        .plugin(
            tauri_plugin_global_shortcut::Builder::new()
                .with_handler(move |app, pressed, event| {
                    if pressed == &shortcut && event.state() == ShortcutState::Pressed {
                        toggle_overlay(app);
                    }
                })
                .build(),
        )
        .manage(Arc::clone(&shared))
        .invoke_handler(tauri::generate_handler![
            show_overlay_command,
            hide_overlay_command,
            toggle_overlay_command,
            set_always_on_top,
            minimize_overlay_command,
            core_status,
            restart_core
        ])
        .setup({
            let setup_shared = Arc::clone(&shared);
            move |app| {
                let handle = app.handle().clone();

                // Alt+Space is a convenience, never a hard dependency: if another
                // app owns it, the tray still summons the overlay.
                if let Err(error) = handle.global_shortcut().register(shortcut) {
                    eprintln!("[aegis] Alt+Space unavailable ({error}); use the tray icon.");
                }

                if let Err(error) = build_tray(&handle) {
                    eprintln!("[aegis] tray unavailable: {error}");
                }

                let supervisor_shared = Arc::clone(&setup_shared);
                thread::spawn(move || supervise_core(handle, supervisor_shared));
                Ok(())
            }
        })
        .on_window_event(|window, event| {
            // Closing hides to the tray; quitting is explicit via tray/menu.
            if let WindowEvent::CloseRequested { api, .. } = event {
                api.prevent_close();
                let _ = window.hide();
            }
        })
        .build(tauri::generate_context!())
        .expect("error while building Aegis AI shell");

    let shutdown_shared = Arc::clone(&shared);
    app.run(move |_app, event| {
        if let RunEvent::Exit = event {
            shutdown_core(&shutdown_shared);
        }
    });
}

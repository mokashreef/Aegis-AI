# Aegis AI — System Architecture

Open-source (Apache-2.0), local-first desktop assistant for **Windows,
macOS and Linux**, by Mohammad Abu Kashreef — Code Elta6ur (كود التطور).
Arabic/English, no mandatory subscription, no required paid API keys.
This document describes what actually exists; planned work lives in
[ROADMAP.md](ROADMAP.md).

## Layers

```mermaid
graph TD
    User([User]) -->|Alt+Space / tray / voice| Shell[Tauri 2 shell - Rust]
    Shell --> HUD[React + TypeScript HUD]
    Shell -->|supervises| Core[aegis-core - Python/FastAPI 127.0.0.1:8420]
    HUD <-->|REST + WebSocket| Core
    Core --> Router[AI runtime router]
    Router --> Ollama[Local Ollama]
    Router -.-> Free[Free zero-key fallback]
    Core --> Tools[Desktop tools - per-OS adapters]
    Core --> DB[(Local SQLite)]
    Core --> Voice[Voice stack - in core bundle]
```

### 1. Tauri 2 shell — `apps/desktop-ui/src-tauri` (Rust)

Owns everything native, identically on the three OSes:

- Overlay window (frameless, always-on-top, close = hide to tray).
- System tray menu (Show / Restart core / Quit), left-click toggles.
- Global **Alt+Space** summon. If another app owns the shortcut, the shell
  logs it and the tray remains the entry point — never a hard failure.
- Single-instance: a second launch summons the running overlay.
- **Core supervision**: adopts an already-healthy core on port 8420 without
  ever killing it; otherwise spawns the bundled `aegis-core` sidecar
  (release) or `python -m aegis_core` (development), waits for
  `GET /api/health`, restarts a crashed core at most 3 times, and stops a
  core it spawned on quit. `AEGIS_CORE_BIN` overrides the binary;
  `AEGIS_STORAGE_DIR` (set by the shell to the per-user app-data dir) keeps
  all state out of the install directory.
- Least-privilege webview capabilities (`capabilities/default.json`): the
  HUD can only hide/show/focus/drag its own window. Tray, shortcut and
  process control live in Rust, not in JavaScript.

The legacy Windows shell (`aegis.py`, pywebview + pystray + Win32 hotkey
hooks) still works on Windows and is marker-gated so it never blocks
macOS/Linux installs.

### 2. HUD — `apps/desktop-ui` (React 18 + TypeScript + Vite)

One UI for every OS and for the browser. It talks to the core at
`http://127.0.0.1:8420` (REST + WebSocket); CORS allows the Tauri origins
(`tauri://localhost`, `http://tauri.localhost`) and the Vite dev server.
Dismissing the overlay uses the Tauri bridge when present, the pywebview
bridge on legacy Windows, and the REST endpoint otherwise.

### 3. Core — `backend/aegis_core` (Python 3.11+, FastAPI)

- **Cross-platform core** (`backend/requirements.txt`): API gateway,
  agent/intent routing (Arabic + English), AI runtime router (local Ollama
  first, free zero-key fallback), SQLite memory, document RAG, reminders,
  plugin registry, desktop tools — and, since v2.0.0, the voice stack
  (faster-whisper STT, edge-tts, ONNX wake word), so push-to-talk works
  out of the box. That is not free: the voice wheels add roughly
  80-100MB of downloads and ~100MB+ to the sidecar, and whisper model
  weights (~75MB tiny / ~145MB base) download once on first use.
- **Windows-only integrations are marker-gated**
  (`sys_platform == "win32"`): pywebview, pystray, pycaw/comtypes volume,
  winocr. Their code paths guard on platform and report unavailable
  elsewhere instead of crashing imports.
- **Optional voice extra** (`backend/requirements-voice.txt`): only Piper
  offline neural TTS, which stays opt-in because of its size. Without it,
  TTS uses edge-tts (free, no key, needs internet) and reports failures
  honestly.
- Storage: `<repo>/storage` in source checkouts; per-user app-data when
  frozen as a sidecar (`%APPDATA%\AegisAI`, `~/Library/Application
  Support/AegisAI`, `$XDG_DATA_HOME/aegis-ai`).

## Packaging & CI

- `scripts/build_sidecar.py` freezes the core (voice stack included) with
  PyInstaller into `src-tauri/binaries/aegis-core-<target-triple>`
  (Tauri `externalBin`).
  PyInstaller cannot cross-compile, so each OS runner builds its own.
- CI (`.github/workflows/ci.yml`): Python tests + Tauri fmt/check/clippy on
  Ubuntu/Windows/macOS, frontend type-check + build.
- Release (`.github/workflows/release.yml`): pushing a `vX.Y.Z` tag builds
  NSIS (Windows), DMG (macOS arm64 + x64), DEB + AppImage (Linux), then a
  single publish job creates a draft GitHub Release with `SHA256SUMS.txt`.
  Bundles are currently unsigned — see [docs/RELEASING.md](docs/RELEASING.md).

## Security posture

- Core binds to `127.0.0.1` only by default; nothing leaves the machine
  unless a feature the user enabled needs it (e.g. free-cloud fallback).
- Destructive actions require confirmation; arbitrary shell execution is
  blocked by default.
- No telemetry, no account, no mandatory cloud. Memory is a local SQLite
  database the user can inspect and delete.

## Repository map

```
Aegis-AI/
├── apps/desktop-ui/          # React HUD
│   └── src-tauri/            # Tauri 2 shell (Rust) + capabilities + sidecar slot
├── backend/
│   ├── aegis_core/           # FastAPI core (agent, ai_runtime, automation,
│   │                         #   desktop, memory, plugins, voice, api)
│   ├── tests/
│   ├── requirements.txt      # cross-platform core, voice stack included
│   ├── requirements-voice.txt# optional extra: Piper offline TTS only
│   └── requirements-dev.txt
├── scripts/                  # sidecar build, env setup, legacy Windows tools
├── docs/                     # RELEASING.md, landing page
├── .github/workflows/        # ci.yml, release.yml, packages.yml
├── aegis.py                  # legacy Windows entrypoint (pywebview shell)
├── ARCHITECTURE.md / ROADMAP.md / README.md / CONTRIBUTING.md
└── LICENSE                   # Apache-2.0
```

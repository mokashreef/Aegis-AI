"""
Aegis AI - Core Daemon Entrypoint.
Starts the FastAPI application, mounts compiled desktop UI assets, registers system tools,
and exposes the HTTP/WebSocket gateway for native desktop interaction.
"""

import asyncio
import json
import os
import signal
import sys
from contextlib import asynccontextmanager
from pathlib import Path
from typing import AsyncGenerator
import uvicorn
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from aegis_core.ai_runtime.router import ai_router
from aegis_core.api.routes import router as api_router
from aegis_core.api.websocket import ws_router
from aegis_core.automation.system_tools import (
    BrightnessControlTool,
    CloseAppTool,
    FocusWindowByTitleTool,
    FocusWindowTool,
    GetClipboardTool,
    GetSystemTelemetryTool,
    LaunchAppTool,
    ListProcessesTool,
    ListWindowsTool,
    MinimizeAllWindowsTool,
    OpenUrlTool,
    QuickNotesTool,
    ScreenCaptureTool,
    AnalyzeScreenTool,
    ExtractScreenTextTool,
    QueryDocumentTool,
    SetTimerTool,
    SetReminderTool,
    ListRemindersTool,
    CancelReminderTool,
    ControlMediaTool,
    SetClipboardTool,
    SnapWindowTool,
    MoveWindowMonitorTool,
    ListMonitorsTool,
    ManageVirtualDesktopTool,
    VolumeControlTool,
)
from aegis_core.config import settings
from aegis_core.desktop.window import overlay_manager
from aegis_core.memory.db import db_engine
from aegis_core.plugins.registry import plugin_registry
from aegis_core.utils.logger import logger


def register_default_tools() -> None:
    """Registers core desktop automation tools into the registry idempotently."""
    tools = [
        LaunchAppTool(),
        OpenUrlTool(),
        CloseAppTool(),
        ListProcessesTool(),
        GetClipboardTool(),
        SetClipboardTool(),
        ListWindowsTool(),
        FocusWindowTool(),
        FocusWindowByTitleTool(),
        MinimizeAllWindowsTool(),
        SnapWindowTool(),
        MoveWindowMonitorTool(),
        ListMonitorsTool(),
        ManageVirtualDesktopTool(),
        VolumeControlTool(),
        BrightnessControlTool(),
        ScreenCaptureTool(),
        AnalyzeScreenTool(),
        ExtractScreenTextTool(),
        QueryDocumentTool(),
        SetTimerTool(),
        SetReminderTool(),
        ListRemindersTool(),
        CancelReminderTool(),
        ControlMediaTool(),
        QuickNotesTool(),
        GetSystemTelemetryTool(),
    ]
    for t in tools:
        if not plugin_registry.get(t.name):
            plugin_registry.register(t)


# Register immediately on module load so CLI/testing has immediate access
register_default_tools()


def _parent_pid_from_env() -> int:
    try:
        return int(os.environ.get("AEGIS_PARENT_PID") or 0)
    except ValueError:
        return 0


def _pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    try:
        import psutil

        return psutil.pid_exists(pid)
    except Exception:
        try:
            os.kill(pid, 0)
            return True
        except OSError:
            return False


async def _parent_watchdog(parent_pid: int) -> None:
    """Exit when the desktop shell that spawned this core is gone.

    The shell kills the core on a clean quit, but a SIGTERM/crash of the
    shell used to leave the core orphaned forever, still owning the port
    (Linux user test, 2026-12-24). The shell passes its pid via
    AEGIS_PARENT_PID; standalone/dev cores without it are untouched.
    """
    while True:
        await asyncio.sleep(2.0)
        if not _pid_alive(parent_pid):
            logger.warning(
                "Desktop shell (pid %s) is gone; shutting the core down "
                "instead of staying orphaned.",
                parent_pid,
            )
            os.kill(os.getpid(), signal.SIGTERM)
            return


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    """Application lifecycle supervisor."""
    logger.info("Initializing %s v%s...", settings.app_name, settings.app_version)

    # 1. Ensure storage directory and database schemas
    settings.ensure_directories()
    db_engine.init_db()

    # 2. Register tools and discover community plugins
    register_default_tools()
    from aegis_core.plugins.loader import plugin_loader

    plugin_loader.discover_and_load_all()
    logger.info(
        "Registered %d automation tools (including community extensions).",
        len(plugin_registry.list_tools()),
    )

    # 3. Everything slow happens in the background (v2.1.0): the core
    # must answer health/WS/commands immediately. Ollama probing, the
    # runtime status log, wake-word start and the whisper download
    # never block startup.
    async def _background_startup() -> None:
        try:
            from aegis_core.settings_service import apply_all_settings

            await asyncio.to_thread(apply_all_settings)
        except Exception as exc:
            logger.debug("Applying persisted settings at startup: %s", exc)
        try:
            from aegis_core.ai_runtime.ollama_provider import OllamaProvider

            ollama_p = OllamaProvider()
            health = await ollama_p.probe_health(timeout_seconds=0.8)
            if ollama_p.is_ollama_installed() and not health.get("server_running"):
                logger.info("Ollama is installed on host; auto-launching daemon in background...")
                ollama_p.ensure_server_started()
        except Exception as exc:
            logger.debug("Ollama background auto-start check: %s", exc)
        try:
            runtime_status = await ai_router.get_system_status()
            logger.info(
                "AI Runtime initialized. Active: %s (Ollama Available: %s, Fallbacks Enabled: %s)",
                runtime_status["active_provider"],
                runtime_status["ollama"].get("server_running", False),
                runtime_status["pollinations_fallback"]["enabled"],
            )
        except Exception as exc:
            logger.debug("AI runtime status probe: %s", exc)

    from aegis_core.voice.wake_word import wake_word_listener
    from aegis_core.api.websocket import broadcast_ws_event

    loop = asyncio.get_running_loop()

    def _on_wake_word_triggered(keyword: str, score: float):
        logger.info("Wake word triggered in supervisor: %s (confidence: %.2f)", keyword, score)
        if loop and loop.is_running():
            asyncio.run_coroutine_threadsafe(
                broadcast_ws_event({
                    "type": "wake_word_triggered",
                    "keyword": keyword,
                    "score": score,
                }),
                loop,
            )

    wake_word_listener.register_callback(_on_wake_word_triggered)

    # Speech model: download/load in a daemon thread from the start so
    # it is ready by the first recording; health reports progress.
    try:
        from aegis_core.voice.stt import stt_engine

        # Persisted user choice wins over the config default.
        from aegis_core.memory.session_manager import session_manager

        chosen = session_manager.get_preference("whisper_model_size", None)
        if chosen and chosen != stt_engine.model_size:
            stt_engine.set_model(chosen)
        else:
            stt_engine.start_background_load()
    except Exception as exc:
        logger.debug("Whisper background warmup notice: %s", exc)

    asyncio.create_task(_background_startup())

    # Start background reminder scheduler worker
    async def _run_reminders_worker():
        from aegis_core.automation.reminder_manager import reminder_manager

        while True:
            try:
                due = reminder_manager.check_due_reminders()
                for r in due:
                    await reminder_manager.trigger_alert(r)
            except asyncio.CancelledError:
                break
            except Exception as exc:
                logger.debug("Reminder loop tick error: %s", exc)
            await asyncio.sleep(1.0)

    reminders_task = asyncio.create_task(_run_reminders_worker())

    parent_pid = _parent_pid_from_env()
    watchdog_task = (
        asyncio.create_task(_parent_watchdog(parent_pid)) if parent_pid else None
    )

    yield

    logger.info("Shutting down %s daemon...", settings.app_name)
    reminders_task.cancel()
    if watchdog_task is not None:
        watchdog_task.cancel()
    try:
        await reminders_task
    except asyncio.CancelledError:
        pass

    from aegis_core.voice.wake_word import wake_word_listener

    wake_word_listener.stop()


class LocalAccessGuardMiddleware:
    """Reject browser requests that did not come from the local UI.

    CORS only stops a foreign website from *reading* responses; it does
    not stop it from *sending* them. Without this guard any page the
    user visits could form-POST to http://127.0.0.1:8420 (toggle the
    wake-word microphone, cancel reminders, start a model download),
    and with DNS rebinding the same page becomes same-origin and can
    also read memory/documents and call tools with a client-supplied
    ``user_confirmed``. The WebSocket gateway already rejects foreign
    origins for exactly this reason; REST now gets the same treatment:

    - ``Origin`` present but not in ``settings.cors_origins`` -> 403.
      Browsers always send Origin on POSTs and WebSocket handshakes;
      a missing Origin means a non-browser local client.
    - ``Host`` naming anything but this machine -> 403 (rebinding:
      the attacker's domain resolves to 127.0.0.1 but keeps its name
      in Host). Skipped when the user deliberately binds all
      interfaces (``host=0.0.0.0``), where LAN access is intended;
      the Origin check still applies there.
    """

    _LOCAL_HOSTS = {"127.0.0.1", "localhost", "tauri.localhost", "::1"}

    def __init__(self, app):
        self.app = app

    def _allowed_hosts(self):
        hosts = set(self._LOCAL_HOSTS)
        bind = (settings.host or "").strip().lower()
        if bind:
            hosts.add(bind)
        if "pytest" in sys.modules:
            # Starlette's TestClient defaults to http://testserver; httpx tests use base_url http://test.
            # Only ever allowed inside a test process, never in the
            # shipped daemon.
            hosts.update({"testserver", "test"})
        return hosts

    @staticmethod
    def _hostname(host_header: str) -> str:
        host = host_header.strip().lower()
        if host.startswith("["):
            return host[1:].split("]", 1)[0]
        return host.split(":", 1)[0]

    async def __call__(self, scope, receive, send):
        if scope.get("type") in ("http", "websocket"):
            headers = {
                k.decode("latin-1").lower(): v.decode("latin-1")
                for k, v in scope.get("headers", [])
            }
            origin = headers.get("origin")
            bind = (settings.host or "").strip().lower()
            host = headers.get("host")
            rejected = False
            if origin is not None and origin not in settings.cors_origins:
                rejected = True
            elif (
                host
                and bind not in ("0.0.0.0", "::", "*")
                and self._hostname(host) not in self._allowed_hosts()
            ):
                rejected = True
            if rejected:
                logger.warning(
                    "Rejected non-local request: host=%s origin=%s path=%s",
                    host, origin, scope.get("path"),
                )
                if scope["type"] == "websocket":
                    await send({"type": "websocket.close", "code": 4403})
                else:
                    body = json.dumps(
                        {"detail": "Forbidden: non-local origin or host"}
                    ).encode("utf-8")
                    await send({
                        "type": "http.response.start",
                        "status": 403,
                        "headers": [
                            (b"content-type", b"application/json"),
                            (b"content-length", str(len(body)).encode("ascii")),
                        ],
                    })
                    await send({"type": "http.response.body", "body": body})
                return
        await self.app(scope, receive, send)


def create_app() -> FastAPI:
    """Factory creating and configuring the primary FastAPI application."""
    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        description="Autonomous, local-first Windows AI companion daemon and automation core.",
        lifespan=lifespan,
    )

    # Configure CORS for local overlay and web development
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Added last so it runs first: foreign websites must not reach the
    # API at all (see LocalAccessGuardMiddleware).
    app.add_middleware(LocalAccessGuardMiddleware)

    # Desktop window control endpoints
    @app.post("/api/desktop/toggle")
    async def toggle_desktop_overlay():
        overlay_manager.toggle()
        return {"visible": overlay_manager.is_visible}

    @app.post("/api/desktop/hide")
    async def hide_desktop_overlay():
        overlay_manager.hide()
        return {"visible": False}

    @app.post("/api/desktop/pin")
    async def toggle_desktop_pin():
        new_state = overlay_manager.toggle_on_top()
        return {"on_top": new_state, "is_on_top": new_state}

    @app.get("/api/desktop/pin")
    async def get_desktop_pin():
        return {"on_top": overlay_manager.is_on_top, "is_on_top": overlay_manager.is_on_top}

    @app.get("/api/desktop/startup")
    async def get_startup_status():
        from aegis_core.desktop.startup import WindowsStartupManager

        return {"enabled": WindowsStartupManager.is_enabled()}

    @app.post("/api/desktop/startup/toggle")
    async def toggle_startup_status():
        from aegis_core.desktop.startup import WindowsStartupManager

        new_state = WindowsStartupManager.toggle()
        return {"enabled": new_state}

    @app.get("/api/system/diagnostics")
    async def get_system_diagnostics():
        import time
        from aegis_core.automation.screen_capture import screen_capture
        from aegis_core.plugins.registry import plugin_registry

        start_time = time.perf_counter()
        screen_ok = False
        screen_latency_ms = 0.0
        try:
            img = screen_capture.capture(target="full")
            screen_latency_ms = round((time.perf_counter() - start_time) * 1000, 2)
            # capture() returns a dict; a failure dict is not None.
            screen_ok = bool(img and img.get("success"))
        except Exception:
            screen_ok = False

        return {
            "status": "healthy",
            "app_name": settings.app_name,
            "app_version": settings.app_version,
            "author": "Aegis AI contributors (open source)",
            "screen_capture_ready": screen_ok,
            "screen_latency_ms": screen_latency_ms,
            "tools_count": len(plugin_registry.list_tools()),
            "silent_mode": True,
            "zero_api_keys_enforced": True,
        }

    # Mount REST and WebSocket routers
    app.include_router(api_router, prefix="/api")
    app.include_router(ws_router)

    @app.get("/health")
    async def health_alias():
        """Alias for /api/health: probing /health used to return the UI
        fallback HTML page, which reads as a broken core."""
        from aegis_core.api.routes import health_check

        return await health_check()

    # Mount compiled React HUD static assets if dist exists
    frontend_dist = Path(__file__).resolve().parent.parent.parent / "apps" / "desktop-ui" / "dist"
    if frontend_dist.exists() and (frontend_dist / "index.html").exists():
        assets_dir = frontend_dist / "assets"
        if assets_dir.exists():
            app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

        @app.get("/{full_path:path}")
        async def serve_frontend(full_path: str):
            file_path = frontend_dist / full_path
            if file_path.exists() and file_path.is_file():
                return FileResponse(file_path)
            return FileResponse(frontend_dist / "index.html")

        logger.info("Mounted static desktop UI bundle from: %s", frontend_dist)
    else:
        logger.warning("Desktop UI bundle missing at: %s. Serving fallback status page.", frontend_dist)

        @app.get("/{full_path:path}")
        async def serve_fallback(full_path: str):
            fallback_html = """<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <title>Aegis AI - Desktop Companion</title>
    <style>
        body { margin: 0; background: #0f172a; color: #f8fafc; font-family: system-ui, sans-serif;
               display: flex align-items: center; justify-content: center; height: 100vh; }
        .card { background: rgba(30, 41, 59, 0.7); border: 1px solid rgba(255,255,255,0.1);
                border-radius: 20px; padding: 32px; max-width: 480px; text-align: center; }
        h1 { margin-top: 0; color: #38bdf8; font-size: 22px; }
        p { color: #94a3b8; font-size: 14px; line-height: 1.6; }
        code { background: #1e293b; padding: 4px 8px; border-radius: 6px; color: #38bdf8; font-family: monospace; }
    </style>
</head>
<body>
    <div class="card">
        <h1>🛡️ Aegis AI Companion</h1>
        <p>The compiled desktop UI bundle was not found at <code>apps/desktop-ui/dist</code>.</p>
        <p>To build the UI, run <code>npm run build</code> inside <code>apps/desktop-ui</code>.</p>
    </div>
</body>
</html>"""
            return HTMLResponse(content=fallback_html, status_code=200)

    return app


app = create_app()


def start():
    """CLI execution entrypoint."""
    uvicorn.run(
        "aegis_core.main:app",
        host=settings.host,
        port=settings.port,
        reload=settings.debug,
        log_level="debug" if settings.debug else "info",
    )


if __name__ == "__main__":
    start()

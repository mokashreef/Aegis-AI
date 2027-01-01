"""
Aegis AI - RESTful API Gateway.
"""

from pathlib import Path
from typing import Any, Dict, List, Optional
from fastapi import APIRouter, File, HTTPException, Query, Response, UploadFile
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel, Field
from aegis_core.agent.planner import agent_planner
from aegis_core.ai_runtime.ollama_provider import OllamaProvider
from aegis_core.ai_runtime.router import ai_router
from aegis_core.config import settings
from aegis_core.memory.session_manager import session_manager
from aegis_core.plugins.registry import plugin_registry
from aegis_core.utils.logger import logger
from aegis_core.utils.system_info import get_system_telemetry
from aegis_core.voice.pipeline import voice_controller
from aegis_core.voice.tts import VOICE_CATALOG, tts_engine
from aegis_core.voice.wake_word import wake_word_listener

router = APIRouter()

# Upload ceilings. The core listens on loopback, but a runaway or hostile
# client must not be able to exhaust memory/disk with an unbounded body:
# audio was read fully into RAM and documents streamed to disk unchecked.
MAX_AUDIO_UPLOAD_BYTES = 25 * 1024 * 1024
MAX_DOCUMENT_UPLOAD_BYTES = 50 * 1024 * 1024
_UPLOAD_CHUNK_BYTES = 1024 * 1024


async def _read_upload_limited(file: UploadFile, max_bytes: int) -> bytes:
    """Reads an upload in chunks, raising 413 past ``max_bytes``."""
    chunks = []
    total = 0
    while True:
        chunk = await file.read(_UPLOAD_CHUNK_BYTES)
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            raise HTTPException(
                status_code=413,
                detail=f"Upload exceeds the {max_bytes // (1024 * 1024)} MB limit.",
            )
        chunks.append(chunk)
    return b"".join(chunks)

# Register the full automation tool set (idempotent). main.py keeps its own
# explicit list; this guarantees newer tools (settings/power/memory-era
# commands) are present in the shared registry regardless of import order.
try:
    from aegis_core.automation import register_default_tools as _register_automation_tools

    _register_automation_tools()
except Exception as _exc:  # pragma: no cover - defensive
    logger.warning("Automation tool registration skipped: %s", _exc)


class CreateTimerRequest(BaseModel):
    duration_seconds: int = Field(description="Timer duration in seconds")
    title: Optional[str] = Field(default="", description="Timer label or purpose")


class CreateReminderRequest(BaseModel):
    target_time: str = Field(description="Time string e.g. '16:30' or 'الساعة 4:30 عصراً'")
    title: Optional[str] = Field(default="", description="Reminder description")


class MediaControlRequest(BaseModel):
    action: str = Field(default="play_pause", description="Action: 'play_pause', 'next', 'previous', 'stop'")


class DocumentQueryRequest(BaseModel):
    query: str = Field(description="Question or prompt about the local documents")
    doc_id: Optional[str] = Field(default=None, description="Optional document ID")


class VisionAnalysisRequest(BaseModel):
    query: Optional[str] = Field(default=None, description="Prompt or question about the screen")
    target: str = Field(default="full", description="Target capture area: 'full' or 'window'")


class WakeWordConfigRequest(BaseModel):
    wake_word: Optional[str] = Field(default=None, description="Active wake word model name (e.g. hey_jarvis, alexa)")
    confidence_threshold: Optional[float] = Field(default=None, description="Confidence threshold [0.0 - 1.0]")


class ChatRequest(BaseModel):
    session_id: Optional[str] = Field(default=None, description="Conversational session ID")
    prompt: str = Field(description="User prompt or desktop command")
    user_confirmed: bool = Field(default=False, description="Whether user explicitly confirmed high-risk action")


class ToolExecuteRequest(BaseModel):
    tool_name: str = Field(description="Name of the registered tool to invoke")
    arguments: Dict[str, Any] = Field(default_factory=dict, description="Tool execution parameters")
    user_confirmed: bool = Field(default=False, description="Confirmation flag for restricted tools")


class SpeakRequest(BaseModel):
    text: str = Field(description="Text to synthesize to speech")
    voice: Optional[str] = Field(default=None, description="Neural voice identifier")
    rate: Optional[str] = Field(default=None, description="Speech rate adjustment")


class VoicePreviewRequest(BaseModel):
    voice: str = Field(description="Voice identifier to preview")
    text: Optional[str] = Field(default=None, description="Sample text to synthesize")
    rate: Optional[str] = Field(default="+0%", description="Speech speed adjustment")


class PullModelRequest(BaseModel):
    model: str = Field(default="qwen2.5:1.5b", description="Model identifier to pull from Ollama")


@router.get("/health")
async def health_check() -> Dict[str, Any]:
    """Instant health check: in-memory state only, never network/model waits.

    The core is ready as soon as this answers; the speech model may
    still be downloading in the background (see stt_status/progress).
    """
    from aegis_core.voice.stt import stt_engine

    stt = stt_engine.get_status()
    return {
        "status": "healthy",
        "ready": True,
        "app": settings.app_name,
        "version": settings.app_version,
        "zero_api_keys_enforced": True,
        "stt_status": stt["stt_status"],
        "stt_progress_percent": stt["progress_percent"],
        "stt_model": stt["model"],
        "stt_recommended_model": stt["recommended_model"],
    }


@router.get("/system/status")
async def system_status() -> Dict[str, Any]:
    """Returns combined hardware, OS, voice, and AI runtime telemetry."""
    telemetry = get_system_telemetry()
    ai_status = await ai_router.get_system_status()
    voice_status = voice_controller.get_status()

    return {
        "telemetry": telemetry,
        "ai_runtime": ai_status,
        "voice": voice_status,
        "wake_word": wake_word_listener.get_status(),
        "version": settings.app_version,
    }


@router.get("/runtime/health")
async def runtime_health() -> Dict[str, Any]:
    """Dedicated AI runtime diagnostic and model discovery."""
    return await ai_router.get_system_status()


@router.post("/ollama/start")
async def start_ollama_server() -> Dict[str, Any]:
    """Attempts to auto-launch local Ollama server if installed."""
    ollama = OllamaProvider()
    started = ollama.ensure_server_started()
    return {"started": started, "installed": ollama.is_ollama_installed()}


@router.post("/models/pull")
async def pull_model(req: PullModelRequest):
    """Streams model downloading progress from the Ollama library."""
    ollama = OllamaProvider()

    async def progress_generator():
        import json
        try:
            async for progress in ollama.pull_model_stream(req.model):
                yield f"data: {json.dumps(progress)}\n\n"
        except Exception as exc:
            yield f"data: {json.dumps({'status': 'error', 'error': str(exc)})}\n\n"

    return StreamingResponse(progress_generator(), media_type="text/event-stream")


@router.get("/models/recommended")
async def recommended_model() -> Dict[str, Any]:
    """The one small model we recommend (best Arabic/size) + pull status."""
    from aegis_core.ai_runtime.model_pull import RECOMMENDED_OLLAMA_MODEL_INFO, model_pull_manager

    return {"recommended": RECOMMENDED_OLLAMA_MODEL_INFO, "pull": model_pull_manager.get_status()}


@router.post("/models/recommended/pull")
async def pull_recommended_model() -> Dict[str, Any]:
    """One-step optional download of qwen2.5:1.5b in the background.

    Returns immediately; poll GET /models/recommended/pull/status.
    Never blocks health/chat and is never mandatory.
    """
    from aegis_core.ai_runtime.model_pull import start_recommended_pull

    return await start_recommended_pull()


@router.get("/models/recommended/pull/status")
async def recommended_pull_status() -> Dict[str, Any]:
    from aegis_core.ai_runtime.model_pull import model_pull_manager

    return model_pull_manager.get_status()


@router.get("/models")
async def list_available_models() -> Dict[str, Any]:
    """Lists models available via local Ollama and zero-cost providers."""
    status = await ai_router.get_system_status()
    return status


@router.get("/sessions")
async def list_sessions(limit: int = Query(default=30, ge=1, le=100)) -> List[Dict[str, Any]]:
    """Retrieves conversation sessions."""
    return session_manager.list_sessions(limit=limit)


@router.post("/sessions")
async def create_session(title: str = "New Conversation") -> Dict[str, Any]:
    """Initializes a new conversational session."""
    session_id = session_manager.create_session(title=title)
    return {"session_id": session_id, "title": title}


@router.get("/sessions/{session_id}/messages")
async def get_session_messages(session_id: str, limit: int = Query(default=100, ge=1, le=200)) -> List[Dict[str, Any]]:
    """Retrieves message history for a session."""
    return session_manager.get_messages(session_id=session_id, limit=limit)


@router.post("/chat")
async def post_chat(req: ChatRequest) -> Dict[str, Any]:
    """Non-streaming conversational endpoint."""
    session_id = req.session_id or session_manager.create_session(title="Quick Chat")
    chunks = []
    ui_action = None
    async for event in agent_planner.execute_task(
        user_prompt=req.prompt,
        session_id=session_id,
        user_confirmed=req.user_confirmed,
    ):
        if event.get("type") == "ui_action":
            # The planner relies on the client to actually start/clear
            # the chat; dropping this event left REST clients with a
            # reply claiming it happened and no way to act on it.
            ui_action = event.get("action")
        elif event.get("type") == "token":
            chunks.append(event.get("delta", ""))
        elif event.get("type") == "confirmation_required":
            # A restricted tool was NOT executed and is waiting for
            # explicit confirmation. Swallowing this event returned
            # empty content, so REST clients could neither tell the
            # user nor re-send with user_confirmed=true.
            return {
                "session_id": session_id,
                "content": event.get("message_ar") or event.get("message_en", ""),
                "confirmation_required": True,
                "tool_name": event.get("tool_name"),
                "arguments": event.get("arguments", {}),
                "message_ar": event.get("message_ar"),
                "message_en": event.get("message_en"),
            }
        elif event.get("type") == "stream_end":
            return {
                "session_id": session_id,
                "content": event.get("full_content", "".join(chunks)),
                "ui_action": event.get("ui_action") or ui_action,
                "plan": event.get("plan"),
                "step_results": event.get("step_results"),
                "latency_ms": event.get("latency_ms"),
                "first_token_ms": event.get("first_token_ms"),
            }

    return {"session_id": session_id, "content": "".join(chunks)}


@router.get("/tools")
async def list_tools() -> List[Dict[str, Any]]:
    """Lists registered desktop automation and utility tools."""
    return plugin_registry.list_tools()


@router.post("/tools/execute")
async def execute_tool(req: ToolExecuteRequest) -> Dict[str, Any]:
    """Executes a registered tool directly."""
    res = await plugin_registry.execute_tool(
        tool_name=req.tool_name,
        arguments=req.arguments,
        user_confirmed=req.user_confirmed,
    )
    return res.to_dict()


# -------------------------------------------------------------
# Real Voice Endpoints (Faster-Whisper STT & Edge Neural TTS)
# -------------------------------------------------------------

@router.get("/voice/voices")
async def get_available_voices() -> List[Dict[str, Any]]:
    """Returns available natural neural voices."""
    return VOICE_CATALOG


@router.post("/voice/transcribe")
async def transcribe_audio(file: UploadFile = File(...)) -> Dict[str, Any]:
    """Transcribes uploaded microphone audio using local Faster-Whisper.

    Never hangs on a model download: while the model prepares in the
    background this returns a clear Arabic error with progress. The
    transcript is returned as both ``text`` and ``transcript``.
    """
    from aegis_core.voice.stt import STTUnavailableError, stt_engine

    cache_dir = settings.storage_dir / "cache"
    cache_dir.mkdir(parents=True, exist_ok=True)
    import uuid as _uuid
    temp_path = cache_dir / f"upload_{_uuid.uuid4().hex}.webm"
    stt_status = stt_engine.get_status()

    try:
        content = await _read_upload_limited(file, MAX_AUDIO_UPLOAD_BYTES)
        if not content:
            notice_ar = (
                "ما وصلني صوت من الميكروفون. تأكد إن الميكروفون موصول وإن إذنه مفعّل "
                "للتطبيق، وبعدها جرّب التسجيل مرة ثانية."
            )
            return {
                "text": "", "transcript": "", "length": 0, "success": False,
                "empty": True, "error": notice_ar, "error_ar": notice_ar,
                "error_en": "No audio arrived from the microphone. Check it is connected and permitted, then record again.",
                "stt_status": stt_status["stt_status"],
                "stt_progress_percent": stt_status["progress_percent"],
            }
        temp_path.write_bytes(content)
        detailed = getattr(voice_controller, "transcribe_audio_file_detailed", None)
        if callable(detailed):
            result = await detailed(temp_path)
            text = result.get("text", "")
            notice_ar = None
            if not text:
                notice_ar = (
                    "سمعت التسجيل بس ما طلع منه كلام واضح. قرّب من الميكروفون، "
                    "تأكد إنه مو مكتوم، وجرّب جملة أقصر وأوضح."
                )
            return {
                "text": text,
                "transcript": text,
                "length": len(text),
                "success": True,
                "empty": len(text) == 0,
                "notice_ar": notice_ar,
                "language": result.get("language"),
                "language_probability": result.get("language_probability"),
                "duration": result.get("duration"),
                "stt_status": "ready",
                "stt_model": stt_engine.model_size,
            }
        text = await voice_controller.transcribe_audio_file(temp_path)
        return {
            "text": text, "transcript": text, "length": len(text),
            "success": True, "empty": len(text) == 0, "language": None,
        }
    except STTUnavailableError as exc:
        logger.error("Audio upload transcription unavailable: %s", exc.message_ar)
        fresh = stt_engine.get_status()
        return {
            "text": "", "transcript": "", "success": False,
            "error": exc.message_ar, "error_ar": exc.message_ar, "error_en": exc.message_en,
            "stt_status": fresh["stt_status"],
            "stt_progress_percent": fresh["progress_percent"],
        }
    except HTTPException:
        raise
    except Exception as exc:
        logger.error("Audio upload transcription failed: %s", exc)
        error_ar = "تعذر تحويل الصوت إلى نص حالياً. جرّب تسجيلاً أوضح أو اكتب طلبك."
        return {
            "text": "", "transcript": "", "success": False,
            "error": error_ar, "error_ar": error_ar,
            "error_en": "Could not transcribe the audio right now. Try a clearer recording or type instead.",
            "stt_status": stt_engine.get_status()["stt_status"],
        }
    finally:
        if temp_path.exists():
            try:
                temp_path.unlink()
            except Exception:
                pass


@router.post("/voice/synthesize")
async def synthesize_speech(req: SpeakRequest):
    """Generates natural neural speech audio bytes (MP3) for browser/webview playback."""
    try:
        audio_bytes = await tts_engine.synthesize_to_bytes(req.text, req.voice, rate=getattr(req, 'rate', None))
    except Exception as exc:
        # Honest Arabic reason (e.g. TTSUnavailableError), never silence.
        logger.error("Speech synthesis failed: %s", exc)
        return Response(status_code=503, content=str(exc))
    if not audio_bytes:
        return Response(
            status_code=503,
            content="تعذر توليد الصوت حالياً. تحقق من الاتصال بالإنترنت وحاول مجدداً.",
        )
    return Response(content=audio_bytes, media_type="audio/mpeg")


@router.post("/voice/speak")
async def speak_text(req: SpeakRequest) -> Dict[str, Any]:
    """Triggers voice speech output through Windows audio system."""
    success = await voice_controller.speak_text(req.text, req.voice, rate=getattr(req, 'rate', None))
    return {"success": success, "text": req.text}


@router.get("/voice/wakeword/status")
async def get_wakeword_status() -> Dict[str, Any]:
    """Returns the live telemetry and state of the background wake word listener."""
    return wake_word_listener.get_status()


@router.post("/voice/wakeword/toggle")
async def toggle_wakeword_listener() -> Dict[str, Any]:
    """Toggle wake word; persisted, non-blocking, honest state returned."""
    from aegis_core.settings_service import settings_snapshot, update_settings

    current = bool(session_manager.get_preference("wake_word_enabled", False))
    update_settings({"wake_word_enabled": not current})
    status = wake_word_listener.get_status()
    status["settings"] = settings_snapshot()
    return status


@router.post("/voice/wakeword/config")
async def update_wakeword_config(req: Dict[str, Any]) -> Dict[str, Any]:
    """Update wake word model/sensitivity; persisted + applied immediately."""
    from aegis_core.settings_service import SettingsValidationError, update_settings

    updates: Dict[str, Any] = {}
    if req.get("wake_word"):
        updates["wake_word_model"] = req["wake_word"]
    if req.get("confidence_threshold") is not None:
        updates["wake_word_threshold"] = req["confidence_threshold"]
    if req.get("enabled") is not None:
        # No bool() coercion: bool("false") is True, so a client
        # sending enabled="false" would turn the mic listener ON.
        # validate_settings requires a real boolean and rejects
        # anything else with HTTP 400 below.
        updates["wake_word_enabled"] = req["enabled"]
    if updates:
        try:
            update_settings(updates)
        except SettingsValidationError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
    return wake_word_listener.get_status()


# -------------------------------------------------------------
# User Settings & Personalization Endpoints
# -------------------------------------------------------------

@router.get("/settings")
async def get_user_settings() -> Dict[str, Any]:
    """Persisted settings + actual live state (desired vs running)."""
    from aegis_core.settings_service import settings_snapshot

    return settings_snapshot()


@router.post("/settings")
async def update_user_settings(req: Dict[str, Any]) -> Dict[str, Any]:
    """Validate -> persist (SQLite, survives restart) -> apply immediately.

    Unknown keys/invalid values are rejected (400, Arabic reason)
    instead of being saved as fake options.
    """
    from aegis_core.settings_service import SettingsValidationError, update_settings

    try:
        return update_settings(req)
    except SettingsValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("/desktop/hotkey")
async def get_desktop_hotkey() -> Dict[str, Any]:
    """Returns the currently active global hotkey and preset options."""
    from aegis_core.desktop.hotkey import PRESET_HOTKEYS, hotkey_manager
    from aegis_core.memory.session_manager import session_manager

    saved = session_manager.get_preference("global_hotkey", "Alt+Space")
    return {
        "current_hotkey": hotkey_manager.current_hotkey or saved,
        "is_running": hotkey_manager.is_running,
        "presets": PRESET_HOTKEYS,
    }


@router.post("/desktop/hotkey")
async def update_desktop_hotkey(req: Dict[str, Any]) -> Dict[str, Any]:
    """Dynamically updates the global hotkey and persists user preference."""
    new_hotkey = req.get("hotkey")
    if not new_hotkey:
        raise HTTPException(status_code=400, detail="لازم تبعت قيمة الاختصار (hotkey).")

    from aegis_core.desktop.hotkey import hotkey_manager
    from aegis_core.memory.session_manager import session_manager

    from aegis_core.settings_service import SettingsValidationError, update_settings

    try:
        snapshot = update_settings({"global_hotkey": new_hotkey})
    except SettingsValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    apply_error = (
        (snapshot.get("apply_report") or {}).get("errors") or {}
    ).get("global_hotkey")
    if apply_error:
        # Persisted but NOT live (e.g. registration refused on this OS):
        # say so instead of claiming the new shortcut already works.
        return {
            "success": False,
            "saved": True,
            "hotkey": hotkey_manager.current_hotkey,
            "requested_hotkey": new_hotkey,
            "message": apply_error,
            "message_en": (
                "Shortcut saved but could not be registered on this "
                "device yet; it will be retried on restart."
            ),
        }
    return {
        "success": True,
        "saved": True,
        "hotkey": hotkey_manager.current_hotkey,
        "message": f"تم تحديث الاختصار العام إلى {hotkey_manager.current_hotkey} وانحفظ.",
        "message_en": f"Global shortcut updated to {hotkey_manager.current_hotkey} and saved.",
    }


@router.get("/voice/catalog")
async def get_voice_catalog() -> List[Dict[str, Any]]:
    """Returns available natural neural voices with metadata and sample texts."""
    return VOICE_CATALOG


@router.post("/voice/preview")
async def preview_voice(req: VoicePreviewRequest):
    """Generates a short audio preview for any selected voice."""
    target_text = req.text
    if not target_text:
        for v in VOICE_CATALOG:
            if v["id"] == req.voice:
                target_text = v.get("sample_text", "مرحباً، هذه عينة صوتية لتجربة الصوت.")
                break
        if not target_text:
            target_text = "Hello, this is a sample audio preview for Aegis AI."

    try:
        audio_bytes = await tts_engine.synthesize_to_bytes(target_text, voice=req.voice, rate=req.rate)
    except Exception as exc:
        logger.error("Voice preview failed: %s", exc)
        return Response(status_code=503, content="تعذر توليد معاينة الصوت حالياً. تحقق من الاتصال وجرّب صوتاً آخر.")
    if not audio_bytes:
        return Response(status_code=503, content="تعذر توليد معاينة الصوت حالياً.")
    media = "audio/wav" if audio_bytes[:4] == b"RIFF" else "audio/mpeg"
    return Response(content=audio_bytes, media_type=media)


@router.post("/sessions/{session_id}/clear")
async def clear_session_history(session_id: str) -> Dict[str, Any]:
    """Clears message history for the specified session."""
    from aegis_core.memory.db import db_engine

    with db_engine.get_connection() as conn:
        conn.execute("DELETE FROM messages WHERE session_id = ?;", (session_id,))
        conn.execute("DELETE FROM tool_executions WHERE session_id = ?;", (session_id,))
    return {"session_id": session_id, "cleared": True}


@router.get("/desktop/installer/status")
async def get_installer_status() -> Dict[str, Any]:
    """One-Click builder removed in v2.2.0 (broken in the bundle);
    the real installer is the Tauri NSIS package from Releases."""
    return {"available": False, "removed": True,
            "message_ar": "منشئ المثبت الداخلي أُزيل لأنه كان مكسوراً؛ المثبت الرسمي هو حزمة الإصدار من صفحة Releases.",
            "message_en": "The in-app installer builder was removed; use the official release package."}

@router.post("/desktop/installer/build")
async def build_desktop_installer() -> Dict[str, Any]:
    return {"success": False, "removed": True,
            "error": "منشئ المثبت الداخلي أُزيل؛ نزّل المثبت الرسمي من صفحة الإصدارات.",
            "error_en": "In-app installer builder removed; download the official installer from Releases."}

@router.post("/desktop/installer/open-folder")
async def open_installer_folder() -> Dict[str, Any]:
    return {"success": False, "removed": True, "error": "هذه الميزة أُزيلت من التطبيق."}

@router.post("/desktop/installer/run")
async def run_desktop_installer() -> Dict[str, Any]:
    return {"success": False, "removed": True, "error": "هذه الميزة أُزيلت من التطبيق."}

@router.post("/desktop/installer/build")
async def build_desktop_installer() -> Dict[str, Any]:
    """Compiles and generates the standalone Windows One-Click Installer executable."""
    from aegis_core.desktop.installer import installer_builder

    try:
        return installer_builder.build_installer()
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/desktop/installer/open-folder")
async def open_installer_folder() -> Dict[str, Any]:
    """Opens Windows Explorer with the compiled installer selected."""
    from aegis_core.desktop.installer import installer_builder

    return installer_builder.open_folder()


@router.post("/desktop/installer/run")
async def run_desktop_installer() -> Dict[str, Any]:
    """Launches the compiled installer executable."""
    from aegis_core.desktop.installer import installer_builder

    try:
        return installer_builder.launch_installer()
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/vision/analyze")
async def analyze_screen_endpoint(req: VisionAnalysisRequest) -> Dict[str, Any]:
    """Captures and analyzes what is displayed on screen via Vision AI."""
    from aegis_core.ai_runtime.vision_analyzer import screen_vision_analyzer

    res = await screen_vision_analyzer.analyze_screen(query=req.query, target=req.target)
    if not res.get("success"):
        raise HTTPException(status_code=500, detail=res.get("error", "Vision analysis failed."))
    return res


@router.get("/vision/latest-screen")
async def get_latest_screen_capture():
    """Returns the latest captured screen image.

    "Latest" means newest by modification time across every capture in
    the screenshots cache; glob order is arbitrary and the fixed
    screen_analysis.jpg name may hold an older frame than a newer
    capture beside it.
    """
    cache_dir = settings.storage_dir / "cache" / "screenshots"
    imgs = list(cache_dir.glob("*.jpg")) + list(cache_dir.glob("*.png"))
    if not imgs:
        raise HTTPException(status_code=404, detail="No screen captures found.")
    screen_file = max(imgs, key=lambda path: path.stat().st_mtime)
    media_type = "image/png" if screen_file.suffix.lower() == ".png" else "image/jpeg"
    return FileResponse(str(screen_file), media_type=media_type)


@router.post("/documents/upload")
async def upload_document(
    file: Optional[UploadFile] = File(None),
    file_path: Optional[str] = Query(None),
) -> Dict[str, Any]:
    """Uploads and indexes a local document into SQLite FTS5 for local RAG."""
    import os
    from aegis_core.memory.document_rag import document_rag_engine

    upload_dir = settings.storage_dir / "cache" / "documents"
    upload_dir.mkdir(parents=True, exist_ok=True)

    if file:
        # The client-supplied filename is untrusted: "../../x" (or the
        # Windows form "..\\..\\x", which POSIX Path treats as one name)
        # would write outside upload_dir. Keep only the final component.
        raw_filename = file.filename or "uploaded_document.txt"
        filename = Path(raw_filename.replace("\\", "/")).name
        if filename in ("", ".", ".."):
            raise HTTPException(status_code=400, detail="Invalid upload filename.")
        target_path = (upload_dir / filename).resolve()
        if not target_path.is_relative_to(upload_dir.resolve()):
                    raise HTTPException(status_code=400, detail="Invalid upload filename.")
        written = 0
        try:
            with open(target_path, "wb") as f:
                while True:
                    chunk = file.file.read(_UPLOAD_CHUNK_BYTES)
                    if not chunk:
                        break
                    written += len(chunk)
                    if written > MAX_DOCUMENT_UPLOAD_BYTES:
                        raise HTTPException(
                            status_code=413,
                            detail=(
                                "Upload exceeds the "
                                f"{MAX_DOCUMENT_UPLOAD_BYTES // (1024 * 1024)} MB limit."
                            ),
                        )
                    f.write(chunk)
        except HTTPException:
            target_path.unlink(missing_ok=True)
            raise
    elif file_path and os.path.exists(file_path):
        target_path = Path(file_path)
        filename = target_path.name
    else:
        raise HTTPException(status_code=400, detail="Either a file upload or valid file_path is required.")

    try:
        return document_rag_engine.index_document(target_path, filename)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/documents")
async def list_documents() -> List[Dict[str, Any]]:
    """Returns all currently indexed local documents."""
    from aegis_core.memory.document_rag import document_rag_engine

    return document_rag_engine.list_documents()


@router.delete("/documents/{doc_id}")
async def delete_document(doc_id: str) -> Dict[str, Any]:
    """Deletes an indexed document and its chunks."""
    from aegis_core.memory.document_rag import document_rag_engine

    if not document_rag_engine.delete_document(doc_id):
        raise HTTPException(status_code=404, detail="Document not found.")
    return {"doc_id": doc_id, "deleted": True}


@router.post("/documents/query")
async def query_documents_endpoint(req: DocumentQueryRequest) -> Dict[str, Any]:
    """Queries indexed documents with grounded citations."""
    from aegis_core.memory.document_rag import document_rag_engine

    return await document_rag_engine.ask_document(query=req.query, doc_id=req.doc_id)


@router.get("/reminders")
async def list_reminders_endpoint(status: Optional[str] = "active") -> List[Dict[str, Any]]:
    """Lists active or recent reminders and timers."""
    from aegis_core.automation.reminder_manager import reminder_manager

    items = reminder_manager.list_reminders(status=status)
    return [it.to_dict() for it in items]


@router.post("/reminders/timer")
async def create_timer_endpoint(req: CreateTimerRequest) -> Dict[str, Any]:
    """Creates a countdown timer."""
    from aegis_core.automation.reminder_manager import reminder_manager

    if req.duration_seconds <= 0:
        raise HTTPException(status_code=400, detail="Duration must be positive integer.")

    item = reminder_manager.create_timer(duration_seconds=req.duration_seconds, title=req.title or "")
    return {"success": True, "reminder": item.to_dict()}


@router.post("/reminders")
async def create_reminder_endpoint(req: CreateReminderRequest) -> Dict[str, Any]:
    """Creates an absolute reminder or alarm."""
    from aegis_core.automation.reminder_manager import reminder_manager

    dt, title = reminder_manager.parse_absolute_time(req.target_time)
    if not dt:
        sec, rel_title = reminder_manager.parse_relative_duration(req.target_time)
        if sec > 0:
            item = reminder_manager.create_timer(duration_seconds=sec, title=req.title or rel_title)
            return {"success": True, "reminder": item.to_dict()}
        raise HTTPException(status_code=400, detail="Unable to parse target time.")

    final_title = req.title.strip() if req.title else title
    item = reminder_manager.create_reminder(due_dt=dt, title=final_title)
    return {"success": True, "reminder": item.to_dict()}


@router.delete("/reminders/{reminder_id}")
async def cancel_reminder_endpoint(reminder_id: str) -> Dict[str, Any]:
    """Cancels a reminder or timer by ID."""
    from aegis_core.automation.reminder_manager import reminder_manager

    ok = reminder_manager.cancel_reminder(reminder_id)
    return {"success": ok, "reminder_id": reminder_id}


@router.post("/reminders/cancel-latest")
async def cancel_latest_timer_endpoint() -> Dict[str, Any]:
    """Cancels the most recent active timer."""
    from aegis_core.automation.reminder_manager import reminder_manager

    ok = reminder_manager.cancel_reminder(None)
    return {"success": ok}


@router.post("/media/control")
async def control_media_endpoint(req: MediaControlRequest) -> Dict[str, Any]:
    """Controls global Windows media playback."""
    from aegis_core.automation.media_manager import media_manager

    return media_manager.execute_action(req.action)


@router.post("/media/play-pause")
async def media_play_pause_endpoint() -> Dict[str, Any]:
    """Toggles play/pause for active global media."""
    from aegis_core.automation.media_manager import media_manager

    return media_manager.play_pause()


@router.post("/media/next")
async def media_next_endpoint() -> Dict[str, Any]:
    """Skips to next media track."""
    from aegis_core.automation.media_manager import media_manager

    return media_manager.next_track()


@router.post("/media/previous")
async def media_previous_endpoint() -> Dict[str, Any]:
    """Skips to previous media track."""
    from aegis_core.automation.media_manager import media_manager

    return media_manager.previous_track()


@router.post("/media/stop")
async def media_stop_endpoint() -> Dict[str, Any]:
    """Stops global media playback."""
    from aegis_core.automation.media_manager import media_manager

    return media_manager.stop()


# -------------------------------------------------------------
# Community Plugins & Modular Tool Endpoints
# -------------------------------------------------------------

@router.get("/plugins")
async def list_plugins_and_tools() -> Dict[str, Any]:
    """Returns metadata for all registered automation tools and active community plugins."""
    from aegis_core.plugins.loader import plugin_loader
    from aegis_core.plugins.registry import plugin_registry

    return {
        "total_tools": len(plugin_registry.list_tools()),
        "tools": plugin_registry.list_tools(),
        "community_plugins": plugin_loader.list_loaded_plugins(),
        "community_plugins_count": len(plugin_loader.list_loaded_plugins()),
    }


@router.post("/plugins/reload")
async def reload_community_plugins() -> Dict[str, Any]:
    """Triggers dynamic auto-discovery and loading from storage/plugins/."""
    from aegis_core.plugins.loader import plugin_loader

    status = plugin_loader.discover_and_load_all()
    return {
        "success": True,
        "discovery_status": status,
        "active_plugins": plugin_loader.list_loaded_plugins(),
    }



# -------------------------------------------------------------
# v2.1.0: teachable routines (known commands only, SQLite)
# -------------------------------------------------------------

class RoutineSaveRequest(BaseModel):
    name: str = Field(description="Routine name, e.g. صباحي")
    commands: List[str] = Field(description="Ordered known commands, e.g. ['افتح كروم', 'صوّر الشاشة']")


class RoutineRunRequest(BaseModel):
    user_confirmed: bool = Field(default=False, description="Confirm sensitive steps")


@router.get("/routines")
async def list_routines() -> Dict[str, Any]:
    from aegis_core.automation.routines import get_routine_store

    routines = get_routine_store().list()
    return {"routines": routines, "count": len(routines)}


@router.post("/routines")
async def save_routine(req: RoutineSaveRequest) -> Dict[str, Any]:
    from aegis_core.automation.routines import get_routine_store

    try:
        saved = get_routine_store().save(req.name, req.commands)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"saved": True, "routine": saved,
            "message_ar": f"تم حفظ روتين «{saved['name']}» ({len(saved['steps'])} خطوات)."}


@router.delete("/routines/{name}")
async def delete_routine(name: str) -> Dict[str, Any]:
    from aegis_core.automation.routines import get_routine_store

    deleted = get_routine_store().delete(name)
    if not deleted:
        raise HTTPException(status_code=404, detail=f"ما لقيت روتين باسم «{name}».")
    return {"deleted": True, "name": name, "message_ar": f"تم حذف روتين «{name}»."}


@router.post("/routines/{name}/run")
async def run_routine(name: str, req: RoutineRunRequest) -> Dict[str, Any]:
    """Run a routine: visible plan + per-step results; sensitive steps
    need user_confirmed=true before anything executes."""
    from aegis_core.automation.routines import (
        execute_steps_events,
        get_routine_store,
        plan_event,
        summarize_results,
    )

    routine = get_routine_store().get(name)
    if routine is None:
        raise HTTPException(status_code=404, detail=f"ما عندي روتين باسم «{name}».")
    events: List[Dict[str, Any]] = []
    done: Dict[str, Any] = {}
    async for event in execute_steps_events(
        plugin_registry, routine["steps"],
        user_confirmed=req.user_confirmed, language="ar",
        title_ar=f"تشغيل روتين «{routine['name']}»:",
        title_en=f"Running routine '{routine['name']}':",
    ):
        if event.get("type") == "steps_done":
            done = event
        else:
            events.append(event)
    results = done.get("results", [])
    return {
        "routine": routine["name"],
        "plan": plan_event(routine["steps"], f"روتين «{routine['name']}»", routine["name"])["steps"],
        "needs_confirmation": bool(done.get("needs_confirmation")),
        "executed": bool(done.get("executed")),
        "step_results": [
            {k: entry[k] for k in ("index", "command", "tool_name", "success", "message", "error")}
            for entry in results
        ],
        "summary_ar": summarize_results(results, len(routine["steps"]), language="ar") if results else None,
        "events": events,
    }


# -------------------------------------------------------------
# v2.0.0: searchable/deletable local memory + voice/onboarding status
# -------------------------------------------------------------

@router.get("/memory/search")
async def search_memory(q: str = Query(default=""), limit: int = Query(default=50, ge=1, le=200)) -> Dict[str, Any]:
    """Searches stored conversation memory. Empty query returns no results."""
    results = session_manager.search_messages(q, limit=limit)
    return {
        "query": q,
        "results": [
            {
                "id": item["id"],
                "role": item["role"],
                "content": item["content"],
                "created_at": item["created_at"],
            }
            for item in results
        ],
    }


@router.delete("/memory/messages/{message_id}")
async def delete_memory_message(message_id: int) -> Dict[str, Any]:
    """Permanently deletes one stored message by id."""
    if not session_manager.delete_message(message_id):
        raise HTTPException(status_code=404, detail="الرسالة غير موجودة في الذاكرة المحلية.")
    return {"id": message_id, "deleted": True}


@router.delete("/memory/all")
async def delete_all_memory() -> Dict[str, Any]:
    """Permanently deletes all stored messages and tool-execution records.

    Sessions and preferences are kept. Returns real deleted counts.
    """
    counts = session_manager.delete_all_messages()
    return {"deleted": True, **counts}


def _fallback_voice_status() -> Dict[str, Any]:
    """Direct, honest voice-stack checks (used when voice.status is absent)."""
    import importlib.util

    stt_package = importlib.util.find_spec("faster_whisper") is not None
    stt_loaded = False
    stt_model = getattr(settings, "whisper_model_size", None)
    try:
        from aegis_core.voice.stt import stt_engine

        stt_loaded = bool(stt_engine.is_loaded())
        stt_model = getattr(stt_engine, "model_size", stt_model)
    except Exception:
        pass
    try:
        from aegis_core.voice.stt import stt_engine as _stt_engine

        _stt_full = _stt_engine.get_status()
    except Exception:
        _stt_full = {}
    if not stt_package:
        stt = {"available": False, "engine": "faster-whisper", "model": stt_model,
               "reason": "محرك التعرف على الصوت غير متوفر في هذه النسخة؛ الكتابة شغالة عادي."}
    elif stt_loaded:
        stt = {"available": True, "engine": "faster-whisper", "model": stt_model, "reason": None}
    else:
        stt = {"available": True, "engine": "faster-whisper", "model": stt_model,
               "reason": "موديل التعرف على الصوت عم يتجهز بالخلفية؛ جرّب التسجيل بعد شوي."}
    stt.update({
        "stt_status": _stt_full.get("stt_status"),
        "progress_percent": _stt_full.get("progress_percent"),
        "download_progress_percent": _stt_full.get("download_progress_percent"),
        "recommended_model": _stt_full.get("recommended_model"),
        "recommended_model_note_ar": _stt_full.get("recommended_model_note_ar"),
        "model_options": _stt_full.get("model_options"),
        "loaded": stt_loaded,
        "state": _stt_full.get("state"),
    })

    edge_tts = importlib.util.find_spec("edge_tts") is not None
    piper_ready = False
    try:
        from aegis_core.voice.piper_engine import piper_engine

        status = piper_engine.get_status() if hasattr(piper_engine, "get_status") else {}
        piper_ready = bool(
            status.get("available") or status.get("installed") or status.get("model_installed")
        )
    except Exception:
        piper_ready = False
    if piper_ready:
        tts = {"available": True, "engine": "piper"}
    elif edge_tts:
        tts = {"available": True, "engine": "edge-tts"}
    else:
        tts = {"available": False, "engine": None}

    wake_stack = (
        importlib.util.find_spec("onnxruntime") is not None
        and importlib.util.find_spec("numpy") is not None
    )
    wake_models = False
    try:
        models_dir = wake_word_listener.engine.models_dir
        wake_models = (models_dir / "melspectrogram.onnx").exists() and (
            models_dir / "embedding_model.onnx"
        ).exists()
    except Exception:
        wake_models = False
    if wake_stack and wake_models:
        wakeword = {"available": True, "reason": None}
    elif not wake_stack:
        wakeword = {"available": False,
                    "reason": "حزم كلمة التنبيه (onnxruntime/numpy) غير مثبتة."}
    else:
        wakeword = {"available": False,
                    "reason": "موديلات كلمة التنبيه غير منزّلة بعد."}

    return {"stt": stt, "tts": tts, "wakeword": wakeword}


async def _voice_status() -> Dict[str, Any]:
    """Voice status via voice.status when present, else direct checks.

    The voice team's module is built in parallel, so its result is merged
    over the honest fallback shape: missing keys never break the API and
    unavailable pieces are never claimed as available by default.
    """
    fallback = _fallback_voice_status()
    try:
        from aegis_core.voice.status import get_voice_status

        result = get_voice_status()
        if hasattr(result, "__await__"):
            result = await result
        if isinstance(result, dict):
            for section in ("stt", "tts", "wakeword"):
                incoming = result.get(section)
                if isinstance(incoming, dict):
                    merged = dict(fallback[section])
                    merged.update({k: v for k, v in incoming.items() if v is not None})
                    # Keep contracted keys AND extras (stt_status/progress…).
                    fallback[section] = merged
    except Exception as exc:
        logger.debug("voice.status unavailable, using direct checks: %s", exc)
    return fallback


@router.get("/voice/status")
async def get_voice_status_endpoint() -> Dict[str, Any]:
    """STT/TTS/wake-word availability, honestly reported."""
    return await _voice_status()


async def _onboarding_status() -> Dict[str, Any]:
    """First-run readiness: provider, Ollama models, voice, Arabic/English hints."""
    voice = await _voice_status()
    ollama_available = False
    ollama_models: List[str] = []
    provider = "offline"
    try:
        ollama = OllamaProvider()
        health = await ollama.probe_health()
        ollama_available = bool(health.get("server_running"))
        ollama_models = [str(m) for m in (health.get("models") or []) if m]
        if ollama_available and ollama_models:
            provider = "ollama"
        elif ollama_available:
            provider = "ollama"
    except Exception as exc:
        logger.debug("Ollama probe failed for onboarding status: %s", exc)

    # The voice team's onboarding helper may add provider/hints; merge
    # defensively without letting it override measured Ollama facts.
    extra_hints_ar: List[str] = []
    extra_hints_en: List[str] = []
    try:
        from aegis_core.voice.status import get_onboarding_status

        result = get_onboarding_status()
        if hasattr(result, "__await__"):
            result = await result
        if isinstance(result, dict):
            # The voice/onboarding helper knows about BYOK/cloud config;
            # prefer its provider label, keep measured Ollama facts ours.
            if isinstance(result.get("provider"), str) and result["provider"]:
                provider = result["provider"]
            extra_hints_ar = [str(h) for h in (result.get("hints_ar") or [])]
            extra_hints_en = [str(h) for h in (result.get("hints_en") or [])]
    except Exception as exc:
        logger.debug("voice onboarding status unavailable: %s", exc)

    hints_ar: List[str] = []
    hints_en: List[str] = []
    if not ollama_available:
        hints_ar.append("Ollama غير شغال: ثبّته وشغّله حتى يشتغل الذكاء المحلي.")
        hints_en.append("Ollama is not running: install and start it for local AI.")
    elif not ollama_models:
        hints_ar.append("Ollama شغال بس ما في أي موديل منزّل: نزّل موديل مثل qwen2.5:1.5b.")
        hints_en.append("Ollama is running but no model is downloaded: pull one, e.g. qwen2.5:1.5b.")
    if not voice["stt"]["available"]:
        hints_ar.append("التعرف على الصوت غير متاح: ثبّت حزم الصوت (requirements-voice.txt).")
        hints_en.append("Speech recognition is unavailable: install the voice requirements.")
    if not voice["tts"]["available"]:
        hints_ar.append("النطق الصوتي غير متاح حالياً.")
        hints_en.append("Text-to-speech is currently unavailable.")
    if not voice["wakeword"]["available"]:
        hints_ar.append("كلمة التنبيه غير متاحة حالياً؛ استخدم زر الميكروفون أو الكتابة.")
        hints_en.append("Wake word is unavailable; use the microphone button or typing.")
    for hint in extra_hints_ar:
        if hint not in hints_ar:
            hints_ar.append(hint)
    for hint in extra_hints_en:
        if hint not in hints_en:
            hints_en.append(hint)

    from aegis_core.ai_runtime.model_pull import RECOMMENDED_OLLAMA_MODEL_INFO, model_pull_manager

    return {
        "provider": provider,
        "ollama_available": ollama_available,
        "ollama_models": ollama_models,
        "ollama_needs_model": bool(ollama_available and not ollama_models),
        "recommended_model": RECOMMENDED_OLLAMA_MODEL_INFO,
        "model_pull": model_pull_manager.get_status(),
        "model_pull_endpoint": "/api/models/recommended/pull",
        "stt_status": voice["stt"].get("stt_status"),
        "stt_progress_percent": voice["stt"].get("progress_percent"),
        "stt_available": bool(voice["stt"]["available"]),
        "tts_available": bool(voice["tts"]["available"]),
        "wakeword_available": bool(voice["wakeword"]["available"]),
        "hints_ar": hints_ar,
        "hints_en": hints_en,
    }


@router.get("/onboarding/status")
async def get_onboarding_status_endpoint() -> Dict[str, Any]:
    """First-run readiness with honest gaps and bilingual hints."""
    return await _onboarding_status()

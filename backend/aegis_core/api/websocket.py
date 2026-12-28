"""
Aegis AI - Real-time WebSocket Protocol Gateway.
Provides token-by-token streaming, tool telemetry, and interactive confirmation cards to the HUD.

v2.0.0 contract:
  inbound : {"type": "user_message", "content": str, "user_confirmed"?: bool}
            {"type": "cancel"}   -> cancels the running task immediately
            {"type": "ping"}     -> {"type": "pong"} (works mid-task)
  outbound: status / stream_start / token / stream_end{latency_ms,first_token_ms}
            tool_start / tool_result / confirmation_required / cancelled / error
            (see aegis_core.agent.planner for the exact event shapes)

The receive loop runs in parallel with the agent task, so cancel and ping are
honoured while a task is streaming instead of queueing behind it.
"""

import asyncio
import json
from typing import Any, Dict, Optional, Set

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from aegis_core.agent.planner import agent_planner, status_event
from aegis_core.config import settings
from aegis_core.utils.logger import logger

ws_router = APIRouter()
_active_websockets: Set[WebSocket] = set()


async def broadcast_ws_event(event: Dict[str, Any]) -> None:
    """Broadcasts real-time events (e.g. reminder alerts) to all connected HUD clients."""
    for ws in list(_active_websockets):
        try:
            await ws.send_json(event)
        except Exception:
            _active_websockets.discard(ws)


@ws_router.websocket("/ws/chat/{session_id}")
async def websocket_chat_endpoint(websocket: WebSocket, session_id: str):
    """Bidirectional WebSocket connection for live desktop assistant interactions."""
    # CORS does not apply to WebSockets: without this check any website the
    # user visits could open ws://127.0.0.1:8420/ws/... from the browser and
    # drive the agent (including client-supplied user_confirmed). Browsers
    # always send Origin on WebSocket handshakes, so reject foreign origins;
    # a missing Origin means a non-browser client (Tauri shell, CLI, tests).
    origin = websocket.headers.get("origin")
    if origin is not None and origin not in settings.cors_origins:
        logger.warning("Rejected WebSocket connection from foreign origin: %s", origin)
        await websocket.close(code=4403)
        return
    await websocket.accept()
    _active_websockets.add(websocket)
    logger.info("WebSocket client connected to session: %s", session_id)

    send_lock = asyncio.Lock()
    current_task: Optional[asyncio.Task] = None

    async def send(event: Dict[str, Any]) -> None:
        async with send_lock:
            await websocket.send_json(event)

    async def run_task(prompt: str, user_confirmed: bool) -> None:
        try:
            async for event in agent_planner.execute_task(
                user_prompt=prompt,
                session_id=session_id,
                user_confirmed=user_confirmed,
            ):
                await send(event)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.error("Error processing agent task: %s", exc, exc_info=True)
            try:
                await send({
                    "type": "error",
                    "message": f"حدث خطأ أثناء تنفيذ الطلب: {exc}",
                })
                await send(status_event("idle"))
            except Exception:
                pass

    async def cancel_current() -> bool:
        """Cancel the running task (if any); True when one was cancelled."""
        nonlocal current_task
        task = current_task
        if task is None or task.done():
            current_task = None
            return False
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        current_task = None
        return task.cancelled()

    try:
        while True:
            raw_text = await websocket.receive_text()
            try:
                data = json.loads(raw_text)
            except json.JSONDecodeError:
                await send({"type": "error", "message": "رسالة غير صالحة (Invalid JSON payload)."})
                continue
            if not isinstance(data, dict):
                await send({"type": "error", "message": "رسالة غير صالحة: يجب أن تكون كائن JSON."})
                continue

            msg_type = data.get("type", "user_message")

            if msg_type == "ping":
                await send({"type": "pong"})
                continue

            if msg_type == "cancel":
                if await cancel_current():
                    await send({"type": "cancelled"})
                    await send(status_event("idle"))
                else:
                    await send(status_event("idle"))
                continue

            if msg_type == "user_message":
                prompt = str(data.get("content", "") or "").strip()
                # Only JSON true confirms a restricted action: bool("false")
                # is True in Python, so truthiness would let a string
                # silently confirm a sensitive tool execution.
                user_confirmed = data.get("user_confirmed") is True
                if not prompt:
                    await send({"type": "error", "message": "الرسالة فارغة. اكتب طلبك أولاً."})
                    continue
                # A new message supersedes a still-running task.
                if await cancel_current():
                    await send({"type": "cancelled"})
                current_task = asyncio.create_task(run_task(prompt, user_confirmed))
                continue

            await send({"type": "error", "message": f"نوع رسالة غير معروف: {msg_type}"})

    except WebSocketDisconnect:
        logger.info("WebSocket client disconnected from session: %s", session_id)
    except Exception as exc:
        logger.error("Unexpected WebSocket error: %s", exc, exc_info=True)
    finally:
        if current_task is not None and not current_task.done():
            current_task.cancel()
            await asyncio.gather(current_task, return_exceptions=True)
        _active_websockets.discard(websocket)

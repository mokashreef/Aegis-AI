"""
Aegis AI - Session & Conversational Memory Manager.
"""

import copy
import json
import uuid
from typing import Any, Dict, List, Optional
from aegis_core.config import STORAGE_DIR
from aegis_core.memory.db import DatabaseEngine, db_engine
from aegis_core.utils.logger import logger

SETTINGS_FILE = STORAGE_DIR / "settings.json"


class SessionManager:
    """Handles session creation, conversation history retrieval, and tool execution logging."""

    def __init__(self, engine: Optional[DatabaseEngine] = None):
        self.engine = engine or db_engine
        # Settings mirror lives beside this engine's database so a
        # restart (or a second engine in tests) reads its own file.
        db_path = getattr(self.engine, "db_path", None)
        self.settings_file = (db_path.parent / "settings.json") if db_path else SETTINGS_FILE
        self._sync_from_file()

    def create_session(self, title: str = "New Conversation", metadata: Optional[Dict[str, Any]] = None) -> str:
        """Generates a new session ID and persists it."""
        session_id = str(uuid.uuid4())
        meta_json = json.dumps(metadata or {})
        with self.engine.get_connection() as conn:
            conn.execute(
                "INSERT INTO sessions (id, title, metadata) VALUES (?, ?, ?);",
                (session_id, title, meta_json),
            )
        logger.debug("Created session %s with title '%s'", session_id, title)
        return session_id

    def list_sessions(self, limit: int = 50) -> List[Dict[str, Any]]:
        """Retrieves recent sessions ordered by latest update."""
        # Clamp like search_messages: SQLite LIMIT -1 means "unlimited",
        # and a None/non-numeric limit must fall back to the default.
        try:
            limit = 50 if isinstance(limit, bool) or limit is None else max(1, min(int(limit), 200))
        except (TypeError, ValueError):
            limit = 50
        with self.engine.get_connection() as conn:
            cursor = conn.execute(
                "SELECT id, title, created_at, updated_at, metadata FROM sessions ORDER BY updated_at DESC LIMIT ?;",
                (limit,),
            )
            rows = cursor.fetchall()
            return [
                {
                    "id": row["id"],
                    "title": row["title"],
                    "created_at": str(row["created_at"]),
                    "updated_at": str(row["updated_at"]),
                    "metadata": json.loads(row["metadata"] or "{}"),
                }
                for row in rows
            ]

    def add_message(
        self,
        session_id: str,
        role: str,
        content: str,
        model: Optional[str] = None,
        tool_calls: Optional[List[Dict[str, Any]]] = None,
    ) -> int:
        """Appends a message to the session's conversational history."""
        tool_calls_json = json.dumps(tool_calls) if tool_calls else None
        with self.engine.get_connection() as conn:
            # Ensure session exists or create on the fly
            conn.execute(
                """
                INSERT INTO sessions (id, title)
                VALUES (?, 'Conversation')
                ON CONFLICT(id) DO UPDATE SET updated_at = CURRENT_TIMESTAMP;
                """,
                (session_id,),
            )

            cursor = conn.execute(
                """
                INSERT INTO messages (session_id, role, content, model, tool_calls)
                VALUES (?, ?, ?, ?, ?);
                """,
                (session_id, role, content, model, tool_calls_json),
            )
            msg_id = cursor.lastrowid or 0
        return msg_id

    def get_messages(self, session_id: str, limit: int = 100) -> List[Dict[str, Any]]:
        """Retrieves messages for a session formatted for LLM context injection.

        Returns the *latest* ``limit`` messages in chronological order.
        Ordering ASC with a LIMIT would pin the context to the first
        ``limit`` messages forever once a session grows past it.
        """
        with self.engine.get_connection() as conn:
            cursor = conn.execute(
                """
                SELECT id, role, content, model, tool_calls, created_at
                FROM (
                    SELECT id, role, content, model, tool_calls, created_at
                    FROM messages
                    WHERE session_id = ?
                    ORDER BY id DESC
                    LIMIT ?
                )
                ORDER BY id ASC;
                """,
                (session_id, max(1, int(limit))),
            )
            rows = cursor.fetchall()
            messages = []
            for row in rows:
                msg = {
                    "id": row["id"],
                    "role": row["role"],
                    "content": row["content"],
                    "model": row["model"],
                    "created_at": str(row["created_at"]),
                }
                if row["tool_calls"]:
                    msg["tool_calls"] = json.loads(row["tool_calls"])
                messages.append(msg)
            return messages

    def search_messages(self, query: str, limit: int = 50) -> List[Dict[str, Any]]:
        """Full-text substring search over stored messages (newest first).

        Uses LIKE with escaped wildcards so Arabic and Latin text are
        matched literally; an empty query returns the most recent
        messages (the memory panel opens on latest).
        """
        # Clamp once for both branches: SQLite LIMIT -1 means
        # "unlimited", so an unclamped negative limit dumped the
        # whole memory, and a huge limit bypassed the 200 cap.
        limit = max(1, min(int(limit), 200))
        q = (query or "").strip()
        if not q:
            # Empty query = most recent memory (panel opens on latest).
            with self.engine.get_connection() as conn:
                rows = conn.execute(
                    "SELECT id, session_id, role, content, created_at FROM messages "
                    "ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
            # Serialize like the search branch: dict(row) leaves
            # created_at as a datetime, which json.dumps rejects.
            return [
                {
                    "id": row["id"],
                    "session_id": row["session_id"],
                    "role": row["role"],
                    "content": row["content"],
                    "created_at": str(row["created_at"]),
                }
                for row in rows
            ]
        escaped = q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        with self.engine.get_connection() as conn:
            cursor = conn.execute(
                """
                SELECT id, session_id, role, content, created_at
                FROM messages
                WHERE content LIKE ? ESCAPE '\\'
                ORDER BY id DESC
                LIMIT ?;
                """,
                (f"%{escaped}%", limit),
            )
            return [
                {
                    "id": row["id"],
                    "session_id": row["session_id"],
                    "role": row["role"],
                    "content": row["content"],
                    "created_at": str(row["created_at"]),
                }
                for row in cursor.fetchall()
            ]

    def delete_message(self, message_id: int) -> bool:
        """Permanently deletes one stored message. True if a row was removed."""
        with self.engine.get_connection() as conn:
            cursor = conn.execute("DELETE FROM messages WHERE id = ?;", (message_id,))
            return cursor.rowcount > 0

    def delete_all_messages(self) -> Dict[str, int]:
        """Permanently deletes all messages and tool-execution records.

        Sessions and user preferences are kept. Returns the real deleted
        row counts so callers never claim more than what happened.
        """
        with self.engine.get_connection() as conn:
            messages = conn.execute("DELETE FROM messages;").rowcount
            executions = conn.execute("DELETE FROM tool_executions;").rowcount
        return {"messages_deleted": messages, "tool_executions_deleted": executions}

    def log_tool_execution(
        self,
        session_id: Optional[str],
        tool_name: str,
        arguments: Dict[str, Any],
        result: Any,
        status: str,
        execution_time_ms: float = 0.0,
    ) -> int:
        """Records a tool execution invocation in the audit log."""
        with self.engine.get_connection() as conn:
            cursor = conn.execute(
                """
                INSERT INTO tool_executions (session_id, tool_name, arguments, result, status, execution_time_ms)
                VALUES (?, ?, ?, ?, ?, ?);
                """,
                (
                    session_id,
                    tool_name,
                    json.dumps(arguments),
                    json.dumps(result) if not isinstance(result, str) else result,
                    status,
                    execution_time_ms,
                ),
            )
            return cursor.lastrowid or 0

    def set_preference(self, key: str, value: Any, sync_file: bool = True) -> None:
        """Stores a persistent user preference in SQLite and optionally mirrors to storage/settings.json."""
        # Always JSON-encode, strings included: get_preference()
        # JSON-decodes on read, so storing a raw string like "123"
        # or "true" would read back as int/bool instead of str.
        # (Reads still fall back to the raw value for legacy rows
        # written before this encoding was applied to strings.)
        val_str = json.dumps(value)
        with self.engine.get_connection() as conn:
            conn.execute(
                """
                INSERT INTO user_preferences (key, value, updated_at)
                VALUES (?, ?, CURRENT_TIMESTAMP)
                ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = CURRENT_TIMESTAMP;
                """,
                (key, val_str),
            )
        if sync_file:
            self._sync_to_file()

    def get_preference(self, key: str, default: Any = None) -> Any:
        """Retrieves a persistent user preference."""
        with self.engine.get_connection() as conn:
            cursor = conn.execute("SELECT value FROM user_preferences WHERE key = ?;", (key,))
            row = cursor.fetchone()
            if not row:
                return default
            val = row["value"]
            try:
                return json.loads(val)
            except Exception:
                return val

    def get_all_preferences(self) -> Dict[str, Any]:
        """Retrieves all user preferences merged with sensible default values."""
        # Deep copy: a shallow copy shares the mutable quick_actions
        # list/dicts with the module defaults, so a caller mutating the
        # returned prefs would pollute defaults for the whole process.
        prefs = copy.deepcopy(DEFAULT_USER_PREFERENCES)
        with self.engine.get_connection() as conn:
            cursor = conn.execute("SELECT key, value FROM user_preferences;")
            for row in cursor.fetchall():
                k = row["key"]
                v = row["value"]
                try:
                    prefs[k] = json.loads(v)
                except Exception:
                    prefs[k] = v
        return prefs

    def update_preferences(self, updates: Dict[str, Any]) -> Dict[str, Any]:
        """Bulk updates user preferences, mirrors to storage/settings.json, and returns the updated state."""
        for key, value in updates.items():
            self.set_preference(key, value, sync_file=False)
        self._sync_to_file()
        return self.get_all_preferences()

    def _sync_to_file(self) -> None:
        """Atomically mirrors user preferences to storage/settings.json for offline file persistence."""
        try:
            prefs = self.get_all_preferences()
            self.settings_file.parent.mkdir(parents=True, exist_ok=True)
            tmp_file = self.settings_file.with_suffix(".tmp")
            with open(tmp_file, "w", encoding="utf-8") as f:
                json.dump(prefs, f, indent=2, ensure_ascii=False)
            tmp_file.replace(self.settings_file)
            logger.debug("Synchronized user settings to %s", self.settings_file)
        except Exception as exc:
            logger.warning("Failed writing settings.json: %s", exc)

    def _sync_from_file(self) -> None:
        """Loads user preferences from storage/settings.json if present on system startup."""
        if not self.settings_file.exists():
            # Generate initial settings.json from defaults
            self._sync_to_file()
            return
        try:
            with open(self.settings_file, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict):
                # SQLite is the source of truth; settings.json is only a
                # mirror. Seed keys the DB does not have yet (fresh DB with
                # an existing file) but never let a stale mirror revert a
                # newer DB value whose mirror write failed or was skipped.
                with self.engine.get_connection() as conn:
                    existing = {
                        row["key"]
                        for row in conn.execute(
                            "SELECT key FROM user_preferences;"
                        ).fetchall()
                    }
                for k, v in data.items():
                    if k not in existing:
                        self.set_preference(k, v, sync_file=False)
                logger.debug("Loaded user preferences from %s", self.settings_file)
        except Exception as exc:
            logger.warning("Failed reading settings.json: %s", exc)


DEFAULT_USER_PREFERENCES: Dict[str, Any] = {
    "theme": "dark",
    "language": "auto",
    "auto_speak": False,
    "tts_voice": "ar-SA-HamedNeural",
    "tts_rate": "+0%",
    # System default browser on every OS; naming Chrome/Comet here sent
    # fresh Linux/macOS users to a browser they may not have installed.
    "default_browser": "default",
    "global_hotkey": "Alt+Space",
    "start_with_windows": False,
    "wake_word_enabled": False,
    "wake_word_model": "hey_jarvis",
    "wake_word_threshold": 0.55,
    "whisper_model_size": "base",
    "incognito_mode": False,
    "persona": "assistant",
    "visual_memory_enabled": False,
    "quick_actions": [
        {
            "id": "yt",
            "title": "Open YouTube",
            "title_ar": "فتح يوتيوب",
            "command": "افتح موقع يوتيوب",
            "icon": "globe",
            "enabled": True,
        },
        {
            "id": "google",
            "title": "Open Google",
            "title_ar": "فتح جوجل",
            "command": "افتح موقع جوجل",
            "icon": "globe",
            "enabled": True,
        },
        {
            "id": "notepad",
            "title": "Open Notes",
            "title_ar": "فتح المفكرة",
            "command": "افتح المفكرة",
            "icon": "app",
            "enabled": True,
        },
        {
            "id": "screenshot",
            "title": "Take Screenshot",
            "title_ar": "أخذ لقطة شاشة",
            "command": "صور الشاشة",
            "icon": "camera",
            "enabled": True,
        },
        {
            "id": "minimize",
            "title": "Show Desktop",
            "title_ar": "إظهار سطح المكتب",
            "command": "صغر كل النوافذ",
            "icon": "layers",
            "enabled": True,
        },
    ],
}

# Global session manager instance
session_manager = SessionManager()


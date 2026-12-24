import { ChatMessage } from "../types";

/**
 * UI-only preferences and conversation history, kept in localStorage on
 * this device. Nothing here is sent anywhere; the core keeps its own
 * memory separately.
 */

// v2.2.0: versioned key — old silently-persisted developer mode
// (technical data in every bubble) resets to OFF on upgrade.
const DEVELOPER_KEY = "aegis_developer_mode_v2";
const SESSIONS_KEY = "aegis_sessions_v1";
const CURRENT_SESSION_KEY = "aegis_current_session";

export function loadDeveloperMode(): boolean {
  try {
    return localStorage.getItem(DEVELOPER_KEY) === "true";
  } catch {
    return false;
  }
}

export function saveDeveloperMode(on: boolean): void {
  try {
    localStorage.setItem(DEVELOPER_KEY, on ? "true" : "false");
  } catch {
    /* storage unavailable — preference simply won't persist */
  }
}

export interface StoredSession {
  id: string;
  title: string;
  updatedAt: number;
  messages: ChatMessage[];
}

const MAX_SESSIONS = 30;
const MAX_MESSAGES_PER_SESSION = 200;
const MAX_CONTENT_CHARS = 8000;

export function loadCurrentSessionId(): string {
  try {
    const existing = localStorage.getItem(CURRENT_SESSION_KEY);
    if (existing) return existing;
  } catch {
    /* fall through */
  }
  return newSessionId();
}

export function saveCurrentSessionId(id: string): void {
  try {
    localStorage.setItem(CURRENT_SESSION_KEY, id);
  } catch {
    /* ignore */
  }
}

export function newSessionId(): string {
  return (
    "session-" +
    Date.now().toString(36) +
    "-" +
    Math.random().toString(36).substring(2, 9)
  );
}

export function loadSessions(): StoredSession[] {
  try {
    const raw = localStorage.getItem(SESSIONS_KEY);
    if (!raw) return [];
    const parsed = JSON.parse(raw);
    if (!Array.isArray(parsed)) return [];
    return parsed
      .filter(
        (s): s is StoredSession =>
          s && typeof s.id === "string" && Array.isArray(s.messages)
      )
      .sort((a, b) => (b.updatedAt || 0) - (a.updatedAt || 0));
  } catch {
    return [];
  }
}

function persistSessions(sessions: StoredSession[]): StoredSession[] {
  let trimmed = sessions.slice(0, MAX_SESSIONS);
  // localStorage quota: drop oldest sessions until the write fits.
  while (trimmed.length > 0) {
    try {
      localStorage.setItem(SESSIONS_KEY, JSON.stringify(trimmed));
      return trimmed;
    } catch {
      trimmed = trimmed.slice(0, -1);
    }
  }
  try {
    localStorage.removeItem(SESSIONS_KEY);
  } catch {
    /* ignore */
  }
  return [];
}

/** Strip transient flags and cap size before persisting a bubble. */
function storableMessage(msg: ChatMessage): ChatMessage {
  return {
    id: msg.id,
    role: msg.role,
    content: (msg.content || "").slice(0, MAX_CONTENT_CHARS),
    timestamp: msg.timestamp,
    ...(msg.isError ? { isError: true } : {}),
    ...(msg.cancelled ? { cancelled: true } : {}),
  };
}

export function sessionTitle(messages: ChatMessage[]): string {
  const firstUser = messages.find((m) => m.role === "user" && m.content.trim());
  const source = firstUser?.content || messages.find((m) => m.content.trim())?.content || "";
  const oneLine = source.replace(/\s+/g, " ").trim();
  return oneLine.length > 60 ? oneLine.slice(0, 60) + "…" : oneLine;
}

/**
 * Upsert one session. An empty conversation removes its stored entry
 * (clearing the chat really clears it from history too).
 */
export function saveSession(
  sessions: StoredSession[],
  id: string,
  messages: ChatMessage[]
): StoredSession[] {
  const meaningful = messages.filter((m) => m.content.trim() || m.streaming);
  const rest = sessions.filter((s) => s.id !== id);
  if (meaningful.length === 0) {
    return persistSessions(rest);
  }
  const entry: StoredSession = {
    id,
    title: sessionTitle(meaningful),
    updatedAt: Date.now(),
    messages: meaningful.slice(-MAX_MESSAGES_PER_SESSION).map(storableMessage),
  };
  return persistSessions([entry, ...rest]);
}

export function deleteSession(
  sessions: StoredSession[],
  id: string
): StoredSession[] {
  return persistSessions(sessions.filter((s) => s.id !== id));
}

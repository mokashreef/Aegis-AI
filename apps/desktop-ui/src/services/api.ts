import {
  AIRuntimeStatus,
  PullProgress,
  SystemTelemetry,
  VoiceStatus,
  WakeWordStatus,
  UserSettings,
  VoiceCatalogItem,
  InstallerStatus,
  DocumentItem,
  DocumentQueryResult,
  ReminderItem,
  MemoryItem,
  OnboardingStatus,
  VoiceServiceStatus,
  HealthStatus,
  SttStatus,
} from "../types";

const API_BASE = "http://127.0.0.1:8420/api";

export async function fetchSystemStatus(): Promise<{
  telemetry: SystemTelemetry;
  ai_runtime: AIRuntimeStatus;
  voice: VoiceStatus;
  wake_word?: WakeWordStatus;
  version: string;
}> {
  const response = await fetch(`${API_BASE}/system/status`);
  if (!response.ok) {
    throw new Error(`Failed to fetch system status: ${response.statusText}`);
  }
  return response.json();
}

export async function executeToolDirectly(
  toolName: string,
  args: Record<string, unknown>,
  confirmed = false
): Promise<{ success: boolean; data?: unknown; error?: string }> {
  const response = await fetch(`${API_BASE}/tools/execute`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      tool_name: toolName,
      arguments: args,
      user_confirmed: confirmed,
    }),
  });
  return response.json();
}

export async function triggerVoiceSpeech(
  text: string,
  voice?: string,
  rate?: string
): Promise<boolean> {
  const response = await fetch(`${API_BASE}/voice/speak`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ text, voice, rate }),
  });
  const data = await response.json();
  return Boolean(data.success);
}

export async function startOllamaServer(): Promise<{ started: boolean; installed: boolean }> {
  const response = await fetch(`${API_BASE}/ollama/start`, {
    method: "POST",
  });
  return response.json();
}

export async function pullModelStream(
  modelName: string,
  onProgress: (progress: PullProgress) => void
): Promise<void> {
  const response = await fetch(`${API_BASE}/models/pull`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ model: modelName }),
  });

  if (!response.ok || !response.body) {
    throw new Error(`Failed to initiate pull: ${response.statusText}`);
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;

    buffer += decoder.decode(value, { stream: true });
    const lines = buffer.split("\n");
    buffer = lines.pop() || "";

    for (const line of lines) {
      if (line.startsWith("data: ")) {
        try {
          const data = JSON.parse(line.slice(6));
          onProgress(data);
        } catch {
          // Ignore partial frames
        }
      }
    }
  }
}

export async function fetchWakeWordStatus(): Promise<WakeWordStatus> {
  const response = await fetch(`${API_BASE}/voice/wakeword/status`);
  return response.json();
}

export async function toggleWakeWord(): Promise<WakeWordStatus> {
  const response = await fetch(`${API_BASE}/voice/wakeword/toggle`, { method: "POST" });
  return response.json();
}

export async function configureWakeWord(config: {
  wake_word?: string;
  confidence_threshold?: number;
}): Promise<WakeWordStatus> {
  const response = await fetch(`${API_BASE}/voice/wakeword/config`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(config),
  });
  return response.json();
}

export async function fetchSettings(): Promise<UserSettings> {
  const response = await fetch(`${API_BASE}/settings`);
  if (!response.ok) {
    throw new Error("Failed fetching user settings");
  }
  return response.json();
}

export async function updateSettings(settings: Partial<UserSettings>): Promise<UserSettings> {
  const response = await fetch(`${API_BASE}/settings`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(settings),
  });
  if (!response.ok) {
    throw new Error("Failed updating user settings");
  }
  return response.json();
}

export async function fetchVoiceCatalog(): Promise<VoiceCatalogItem[]> {
  const response = await fetch(`${API_BASE}/voice/catalog`);
  if (!response.ok) {
    throw new Error("Failed fetching voice catalog");
  }
  return response.json();
}

let activePreviewAudio: HTMLAudioElement | null = null;

export async function playVoicePreview(voice: string, rate = "+0%", text?: string): Promise<void> {
  if (activePreviewAudio) {
    activePreviewAudio.pause();
    activePreviewAudio = null;
  }

  const response = await fetch(`${API_BASE}/voice/preview`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ voice, rate, text }),
  });

  if (!response.ok) {
    throw new Error("Failed synthesizing voice preview");
  }

  const blob = await response.blob();
  const audioUrl = URL.createObjectURL(blob);
  const audio = new Audio(audioUrl);
  activePreviewAudio = audio;
  audio.onended = () => {
    URL.revokeObjectURL(audioUrl);
    activePreviewAudio = null;
  };
  await audio.play();
}

export async function clearSessionHistory(sessionId: string): Promise<boolean> {
  const response = await fetch(`${API_BASE}/sessions/${sessionId}/clear`, {
    method: "POST",
  });
  return response.ok;
}

export async function fetchInstallerStatus(): Promise<InstallerStatus> {
  const response = await fetch(`${API_BASE}/desktop/installer/status`);
  if (!response.ok) {
    throw new Error("Failed fetching installer status");
  }
  return response.json();
}

export async function buildOneClickInstaller(): Promise<InstallerStatus> {
  const response = await fetch(`${API_BASE}/desktop/installer/build`, {
    method: "POST",
  });
  if (!response.ok) {
    const err = await response.json().catch(() => ({ detail: "Build failed" }));
    throw new Error(err.detail || "Failed to build installer");
  }
  return response.json();
}

export async function openInstallerFolder(): Promise<void> {
  await fetch(`${API_BASE}/desktop/installer/open-folder`, {
    method: "POST",
  });
}

export async function launchInstaller(): Promise<void> {
  await fetch(`${API_BASE}/desktop/installer/run`, {
    method: "POST",
  });
}


export async function uploadDocument(file: File): Promise<DocumentItem> {
  const formData = new FormData();
  formData.append("file", file);

  const response = await fetch(`${API_BASE}/documents/upload`, {
    method: "POST",
    body: formData,
  });

  if (!response.ok) {
    const err = await response.json().catch(() => ({ detail: "Upload failed" }));
    throw new Error(err.detail || "Failed to upload document");
  }

  const data = await response.json();
  return data.document || data;
}

export async function fetchDocuments(): Promise<DocumentItem[]> {
  const response = await fetch(`${API_BASE}/documents`);
  if (!response.ok) {
    throw new Error("Failed to fetch documents");
  }
  return response.json();
}

export async function deleteDocument(docId: string): Promise<boolean> {
  const response = await fetch(`${API_BASE}/documents/${docId}`, {
    method: "DELETE",
  });
  return response.ok;
}

export async function queryDocument(query: string, docId?: string): Promise<DocumentQueryResult> {
  const response = await fetch(`${API_BASE}/documents/query`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ query, doc_id: docId }),
  });
  if (!response.ok) {
    const err = await response.json().catch(() => ({ detail: "Query failed" }));
    throw new Error(err.detail || "Failed to query document");
  }
  return response.json();
}


export async function fetchReminders(status = "active"): Promise<ReminderItem[]> {
  const response = await fetch(`${API_BASE}/reminders?status=${status}`);
  if (!response.ok) {
    throw new Error("Failed to fetch reminders");
  }
  return response.json();
}

export async function createTimer(duration_seconds: number, title = ""): Promise<ReminderItem> {
  const response = await fetch(`${API_BASE}/reminders/timer`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ duration_seconds, title }),
  });
  if (!response.ok) {
    const err = await response.json().catch(() => ({ detail: "Failed to create timer" }));
    throw new Error(err.detail || "Failed to create timer");
  }
  const data = await response.json();
  return data.reminder;
}

export async function cancelReminder(reminderId?: string): Promise<boolean> {
  if (reminderId) {
    const response = await fetch(`${API_BASE}/reminders/${reminderId}`, { method: "DELETE" });
    return response.ok;
  }
  const response = await fetch(`${API_BASE}/reminders/cancel-latest`, { method: "POST" });
  return response.ok;
}


export async function controlMedia(action: "play_pause" | "next" | "previous" | "stop"): Promise<{ success: boolean; action: string }> {
  const response = await fetch(`${API_BASE}/media/control`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ action }),
  });
  return response.json();
}

// ---------------------------------------------------------------------------
// v2.0.0 core contract. Every helper fails loudly with the core's own message
// (or a clear network error) so the UI can be honest instead of silent.
// ---------------------------------------------------------------------------

async function readErrorMessage(response: Response): Promise<string> {
  const data = (await response.json().catch(() => null)) as
    | { detail?: unknown; message?: unknown; error?: unknown }
    | null;
  const raw = data?.detail ?? data?.message ?? data?.error;
  if (typeof raw === "string" && raw.trim()) return raw;
  return `HTTP ${response.status} ${response.statusText}`.trim();
}

/**
 * Normalize the core's `stt_status` whatever shape it arrives in (string,
 * or object with state/status/phase + progress fields). Unknown shapes
 * return undefined so the UI stays silent instead of guessing.
 */
export function parseSttStatus(raw: unknown): SttStatus | undefined {
  if (raw === null || raw === undefined) return undefined;
  const obj: Record<string, unknown> =
    typeof raw === "string" ? { state: raw } : (raw as Record<string, unknown>);
  if (typeof obj !== "object") return undefined;

  const stateRaw = obj.state ?? obj.status ?? obj.phase;
  const state = typeof stateRaw === "string" ? stateRaw.toLowerCase() : undefined;

  const num = (...keys: string[]): number | undefined => {
    for (const k of keys) {
      const v = obj[k];
      if (typeof v === "number" && Number.isFinite(v)) return v;
    }
    return undefined;
  };
  let percent = num("percent", "progress_percent", "progress");
  if (percent !== undefined && percent > 0 && percent <= 1) percent *= 100;
  if (percent !== undefined) percent = Math.min(100, Math.max(0, percent));
  const downloadedBytes = num(
    "downloaded_bytes",
    "completed_bytes",
    "bytes_downloaded",
    "downloaded"
  );
  const totalBytes = num("total_bytes", "size_bytes", "total", "size");
  if (percent === undefined && downloadedBytes && totalBytes) {
    percent = Math.min(100, Math.round((downloadedBytes / totalBytes) * 100));
  }

  const downloading =
    obj.downloading === true ||
    state === "downloading" ||
    state === "preparing" ||
    state === "loading" ||
    state === "fetching";
  const ready =
    obj.available === true ||
    obj.ready === true ||
    state === "ready" ||
    state === "available" ||
    state === "loaded";

  if (!state && !downloading && !ready && percent === undefined) return undefined;
  return {
    state,
    model: typeof obj.model === "string" ? obj.model : undefined,
    percent,
    downloadedBytes,
    totalBytes,
    message:
      typeof obj.message === "string"
        ? obj.message
        : typeof obj.detail === "string"
          ? obj.detail
          : undefined,
    downloading: downloading && !ready,
    ready,
  };
}

export async function fetchHealth(): Promise<HealthStatus> {
  const response = await fetch(`${API_BASE}/health`);
  if (!response.ok) throw new Error(await readErrorMessage(response));
  const data = await response.json();
  return {
    version: typeof data?.version === "string" ? data.version : undefined,
    stt_status: parseSttStatus(data?.stt_status ?? data?.stt),
  };
}

export async function fetchVoiceServiceStatus(): Promise<VoiceServiceStatus> {
  const response = await fetch(`${API_BASE}/voice/status`);
  if (!response.ok) throw new Error(await readErrorMessage(response));
  const data = await response.json();
  // Tolerate a partial/older payload without inventing availability.
  return {
    stt: data?.stt ?? { available: false, reason: "unknown" },
    tts: data?.tts ?? { available: false },
    wakeword: data?.wakeword ?? { available: false },
  };
}

/**
 * Upload one push-to-talk recording for transcription.
 * Throws with the core's message when STT is unavailable or fails.
 */
export async function transcribeAudio(
  blob: Blob,
  filename = "mic_input.webm"
): Promise<{ text: string; language?: string }> {
  const formData = new FormData();
  formData.append("file", blob, filename);
  const response = await fetch(`${API_BASE}/voice/transcribe`, {
    method: "POST",
    body: formData,
  });
  if (!response.ok) throw new Error(await readErrorMessage(response));
  const data = await response.json();
  if (data && data.success === false) {
    throw new Error(
      (typeof data.error === "string" && data.error) ||
        (typeof data.message === "string" && data.message) ||
        "Transcription failed"
    );
  }
  return { text: typeof data?.text === "string" ? data.text : "", language: data?.language };
}

export async function fetchOnboardingStatus(): Promise<OnboardingStatus> {
  const response = await fetch(`${API_BASE}/onboarding/status`);
  if (!response.ok) throw new Error(await readErrorMessage(response));
  const data = await response.json();
  return {
    provider: typeof data?.provider === "string" ? data.provider : undefined,
    ollama_available: Boolean(data?.ollama_available),
    ollama_models: Array.isArray(data?.ollama_models) ? data.ollama_models.map(String) : [],
    stt_available: Boolean(data?.stt_available),
    tts_available: Boolean(data?.tts_available),
    wakeword_available: Boolean(data?.wakeword_available),
    hints_ar: Array.isArray(data?.hints_ar) ? data.hints_ar.map(String) : [],
    hints_en: Array.isArray(data?.hints_en) ? data.hints_en.map(String) : [],
    stt_status: parseSttStatus(data?.stt_status ?? data?.stt),
  };
}

export async function searchMemory(query: string): Promise<MemoryItem[]> {
  const response = await fetch(`${API_BASE}/memory/search?q=${encodeURIComponent(query)}`);
  if (!response.ok) throw new Error(await readErrorMessage(response));
  const data = await response.json();
  const rows = Array.isArray(data) ? data : data?.results;
  if (!Array.isArray(rows)) return [];
  return rows.map((r: Record<string, unknown>, i: number) => ({
    id: (r.id as string | number) ?? `row-${i}`,
    role: typeof r.role === "string" ? r.role : "assistant",
    content: typeof r.content === "string" ? r.content : "",
    created_at: typeof r.created_at === "string" ? r.created_at : undefined,
  }));
}

export async function deleteMemoryMessage(id: string | number): Promise<void> {
  const response = await fetch(`${API_BASE}/memory/messages/${encodeURIComponent(String(id))}`, {
    method: "DELETE",
  });
  if (!response.ok) throw new Error(await readErrorMessage(response));
}

export async function clearAllMemory(): Promise<void> {
  const response = await fetch(`${API_BASE}/memory/all`, { method: "DELETE" });
  if (!response.ok) throw new Error(await readErrorMessage(response));
}

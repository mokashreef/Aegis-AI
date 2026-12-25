export type MessageRole = "system" | "user" | "assistant" | "tool";

export interface ChatMessage {
  id: string;
  role: MessageRole;
  content: string;
  timestamp: string;
  model?: string;
  provider?: string;
  toolCalls?: Array<{
    name: string;
    arguments: Record<string, unknown>;
  }>;
  /** True while tokens are still streaming into this bubble. */
  streaming?: boolean;
  /** True when the user cancelled this reply mid-stream. */
  cancelled?: boolean;
  /** True for an honest error bubble from the core. */
  isError?: boolean;
  latencyMs?: number;
  firstTokenMs?: number;
}

export interface ToolActivity {
  id: string;
  toolName: string;
  arguments: Record<string, unknown>;
  status: "pending" | "success" | "error" | "requires_confirmation" | "cancelled";
  result?: {
    success?: boolean;
    message?: string;
    error?: string;
    [key: string]: unknown;
  };
}

/** Live agent state pushed by the core over the WebSocket. */
export type AgentState = "idle" | "listening" | "thinking" | "executing" | "speaking";

export interface AgentStatus {
  state: AgentState;
  labelAr?: string;
  labelEn?: string;
}

export interface ConfirmationRequest {
  toolName: string;
  arguments: Record<string, unknown>;
  messageAr?: string;
  messageEn?: string;
}

/** GET /api/voice/status (v2 contract). */
export interface VoiceServiceStatus {
  stt: { available: boolean; engine?: string; model?: string; reason?: string };
  tts: { available: boolean; engine?: string; reason?: string };
  wakeword: { available: boolean; reason?: string };
}

/**
 * Speech-model state as reported by the core in GET /api/health
 * (`stt_status`) and possibly onboarding status. Every field is optional:
 * the UI only ever shows what the core actually reported (a percent is
 * shown only when the core sent one — never invented).
 */
export interface SttStatus {
  /** Raw state string from the core, e.g. "downloading" | "ready". */
  state?: string;
  model?: string;
  /** 0..100, only when the core reported real progress. */
  percent?: number;
  downloadedBytes?: number;
  totalBytes?: number;
  message?: string;
  /** Derived: the core says the voice model is still being fetched/prepared. */
  downloading: boolean;
  /** Derived: the core says speech recognition is usable. */
  ready: boolean;
}

/** GET /api/health (only the fields the UI consumes). */
export interface HealthStatus {
  version?: string;
  stt_status?: SttStatus;
}

/** GET /api/onboarding/status (v2 contract). */
export interface OnboardingStatus {
  provider?: string;
  ollama_available: boolean;
  ollama_models: string[];
  stt_available: boolean;
  tts_available: boolean;
  wakeword_available: boolean;
  hints_ar: string[];
  hints_en: string[];
  stt_status?: SttStatus;
}

/** One row from GET /api/memory/search. */
export interface MemoryItem {
  id: string | number;
  role: string;
  content: string;
  created_at?: string;
}

export interface SystemTelemetry {
  os: {
    system: string;
    release: string;
    version: string;
    architecture: string;
  };
  cpu: {
    physical_cores: number;
    logical_cores: number;
    usage_percent: number;
  };
  memory: {
    total_gb: number;
    available_gb: number;
    percent_used: number;
  };
  disk: {
    total_gb: number;
    free_gb: number;
    percent_used: number;
  };
}

export interface RecommendedModel {
  id: string;
  name: string;
  size_mb: number;
  description: string;
}

export interface OllamaHealth {
  server_running: boolean;
  installed_on_host: boolean;
  status: "ready" | "needs_model" | "offline";
  reason: string | null;
  models: string[];
  model_count: number;
  host: string;
  recommended_models: RecommendedModel[];
}

export interface AIRuntimeStatus {
  active_provider: string;
  tokens_per_second: number;
  ollama: OllamaHealth;
  pollinations_fallback: {
    available: boolean;
    enabled: boolean;
    notice: string;
  };
  zero_api_keys_enforced: boolean;
}

export interface VoiceStatus {
  enabled: boolean;
  state: "idle" | "listening" | "transcribing" | "speaking";
  whisper_model: string;
  piper_voice: string;
}

export interface PullProgress {
  status: string;
  digest?: string;
  total_bytes?: number;
  completed_bytes?: number;
  percent: number;
  model: string;
}

export interface WakeWordStatus {
  is_running: boolean;
  available?: boolean;
  microphone_available?: boolean;
  enabled?: boolean;
  desired_enabled?: boolean;
  state?: "listening" | "starting" | "error" | "disabled";
  starting?: boolean;
  last_error_ar?: string | null;
  last_error_en?: string | null;
  active_model: string;
  available_models: string[];
  confidence_threshold: number;
  cooldown_seconds: number;
  engine_initialized: boolean;
}

export interface QuickActionItem {
  id: string;
  title: string;
  title_ar: string;
  command: string;
  icon: "globe" | "app" | "camera" | "layers" | "terminal" | "volume" | "clipboard";
  enabled: boolean;
}

export interface VoiceCatalogItem {
  id: string;
  name: string;
  name_en: string;
  gender: "Male" | "Female";
  lang: string;
  lang_name: string;
  sample_text: string;
}

export interface PresetHotkey {
  id: string;
  label: string;
  desc_ar?: string;
}

export interface UserSettings {
  theme: "dark" | "oled" | "light" | "system";
  language: "auto" | "ar" | "en";
  auto_speak: boolean;
  tts_voice: string;
  tts_rate: string;
  default_browser: "chrome" | "comet" | "msedge" | "brave" | "firefox" | "default";
  global_hotkey?: string;
  preset_hotkeys?: PresetHotkey[];
  start_with_windows: boolean;
  platform?: string;
  wake_word_enabled?: boolean;
  /** Whisper model size the user picked (e.g. "base"); core may reject it. */
  stt_model?: string;
  whisper_model_size?: string;
  favorite_sites?: Record<string, string>;
  incognito_mode?: boolean;
  persona?: "assistant" | "teacher" | "developer" | "writer" | "analyst";
  visual_memory_enabled?: boolean;
  quick_actions: QuickActionItem[];
}

export interface InstallerStatus {
  available: boolean;
  version: string;
  file_name: string | null;
  file_path: string | null;
  size_bytes: number;
  size_mb: number;
  sha256: string | null;
  last_modified: string | null;
}


export interface DocumentItem {
  id: string;
  filename: string;
  file_type: string;
  file_size: number;
  chunk_count: number;
  summary?: string;
  created_at: string;
}

export interface DocumentSource {
  page: number;
  chunk_index: number;
  snippet: string;
}

export interface DocumentQueryResult {
  success: boolean;
  query: string;
  answer: string;
  doc_id?: string;
  filename?: string;
  sources: DocumentSource[];
  chunks_retrieved?: number;
}


export interface ReminderItem {
  id: string;
  title: string;
  due_timestamp: number;
  due_time_str: string;
  duration_seconds: number;
  remind_type: "timer" | "reminder" | "alarm";
  status: "active" | "completed" | "cancelled";
  created_at: string;
  remaining_seconds?: number;
}

import React, { useState, useRef, useEffect, useCallback } from "react";
import {
  Send,
  Mic,
  Sparkles,
  Eye,
  Activity,
  Clipboard,
  Bot,
  User,
  Volume2,
  X,
  Radio,
  Pin,
  PinOff,
  Camera,
  Settings as SettingsIcon,
  Paperclip,
  FileText,
  Loader2,
  Bell,
  Clock,
  Play,
  SkipForward,
  SkipBack,
  Headphones,
  Minus,
  Square,
  Brain,
  Languages,
  Ellipsis,
  ShieldAlert,
  Trash2,
  AlertTriangle,
  Info,
  Timer,
  History,
  SquarePen,
  Check,
  Maximize2,
  Minimize2,
} from "lucide-react";
import { AudioWaveform } from "./AudioWaveform";
import { ActionCard } from "./ActionCard";
import { MessageContent } from "./MessageContent";
import { ModelSetupBanner } from "./ModelSetupBanner";
import { SystemTelemetryModal } from "./SystemTelemetryModal";
import { SettingsModal } from "./SettingsModal";
import { OnboardingCard, SttDownloadProgress } from "./OnboardingCard";
import { MemoryPanel } from "./MemoryPanel";
import { HistoryPanel } from "./HistoryPanel";
import {
  StoredSession,
  deleteSession,
  loadCurrentSessionId,
  loadDeveloperMode,
  loadSessions,
  newSessionId,
  saveCurrentSessionId,
  saveDeveloperMode,
  saveSession,
} from "../services/uiStore";
import { useAegisWebSocket } from "../hooks/useAegisWebSocket";
import { useMicrophoneCapture, VoiceNoticeKind } from "../hooks/useMicrophoneCapture";
import {
  fetchSettings,
  fetchSystemStatus,
  fetchWakeWordStatus,
  fetchHealth,
  fetchVoiceServiceStatus,
  toggleWakeWord,
  triggerVoiceSpeech,
  updateSettings,
  uploadDocument,
  fetchReminders,
  cancelReminder,
  controlMedia,
} from "../services/api";
import {
  AgentState,
  ChatMessage,
  SttStatus,
  SystemTelemetry,
  AIRuntimeStatus,
  ToolActivity,
  WakeWordStatus,
  UserSettings,
  DocumentItem,
  ReminderItem,
  VoiceServiceStatus,
} from "../types";
import { Lang, STRINGS } from "../i18n";

const ONBOARDED_KEY = "aegis_onboarded_v2";
const LANG_KEY = "aegis_lang";

const STATE_DOT: Record<AgentState, string> = {
  idle: "bg-emerald-400 text-emerald-400/40",
  listening: "bg-rose-400 text-rose-400/40",
  thinking: "bg-amber-400 text-amber-400/40",
  executing: "bg-sky-400 text-sky-400/40",
  speaking: "bg-violet-400 text-violet-400/40",
};

function normalizeForDedup(text: string): string {
  return text
    .replace(/[*_`#>]/g, "")
    .replace(/\s+/g, " ")
    .trim()
    .toLowerCase();
}

/**
 * The core often repeats a tool's result text as the assistant bubble,
 * so the same sentence showed twice (bubble + result card). The card
 * owns the details; the bubble keeps only what the card does not say,
 * or a short human summary when nothing else remains.
 */
function dedupBubbleContent(
  msg: ChatMessage,
  tools: ToolActivity[],
  lang: Lang
): string {
  if (msg.role !== "assistant" || msg.streaming || tools.length === 0) {
    return msg.content;
  }
  const toolTexts = tools
    .map((a) => String(a.result?.message || a.result?.error || "").trim())
    .filter(Boolean);
  if (toolTexts.length === 0) return msg.content;
  const normalizedTools = toolTexts.map(normalizeForDedup);
  const whole = normalizeForDedup(msg.content);
  if (!whole) return msg.content;

  const duplicated =
    normalizedTools.some((tt) => tt && (whole === tt || whole.includes(tt) || tt.includes(whole)));
  if (!duplicated) return msg.content;

  // Keep any lines of the bubble that the card does not already show.
  const kept = msg.content
    .split(/\n+/)
    .map((line) => line.trim())
    .filter((line) => {
      const n = normalizeForDedup(line);
      return n.length > 0 && !normalizedTools.some((tt) => tt.includes(n) || n.includes(tt));
    });
  if (kept.join(" ").trim().length >= 12) return kept.join("\n");

  const t = STRINGS[lang];
  const shot = tools.some(
    (a) => a.toolName === "capture_screen" && a.status === "success"
  );
  const failed = tools.some((a) => a.status === "error");
  if (failed) return lang === "ar" ? "ما تمت العملية، والتفاصيل بالبطاقة تحت." : "That didn't complete; details are in the card below.";
  return `${shot ? t.screenshotDone : t.toolDoneShort} ${t.resultInCard}`;
}

export const CompanionOverlay: React.FC = () => {
  const [sessionId, setSessionId] = useState<string>(() => loadCurrentSessionId());
  const [sessions, setSessions] = useState<StoredSession[]>(() => loadSessions());
  const [showHistory, setShowHistory] = useState(false);
  const [developerMode, setDeveloperMode] = useState<boolean>(() => loadDeveloperMode());
  const developerModeRef = useRef(developerMode);
  developerModeRef.current = developerMode;

  const handleDeveloperModeChange = useCallback((on: boolean) => {
    setDeveloperMode(on);
    saveDeveloperMode(on);
  }, []);
  const [lang, setLang] = useState<Lang>(() =>
    localStorage.getItem(LANG_KEY) === "en" ? "en" : "ar"
  );
  const t = STRINGS[lang];
  const langRef = useRef(lang);
  langRef.current = lang;

  const [userSettings, setUserSettings] = useState<UserSettings | null>(null);
  const [isSettingsOpen, setIsSettingsOpen] = useState(false);
  const [showTelemetry, setShowTelemetry] = useState(false);
  const [showMemory, setShowMemory] = useState(false);
  const [showOnboarding, setShowOnboarding] = useState(
    () => localStorage.getItem(ONBOARDED_KEY) !== "true"
  );
  const [menuOpen, setMenuOpen] = useState(false);
  const [input, setInput] = useState("");
  const [notice, setNotice] = useState<{ text: string; tone: "info" | "warn" } | null>(null);
  const noticeTimer = useRef<number | undefined>(undefined);
  const nearBottomRef = useRef(true);

  const showNotice = useCallback((text: string, tone: "info" | "warn" = "info", ms = 4500) => {
    setNotice({ text, tone });
    if (noticeTimer.current) window.clearTimeout(noticeTimer.current);
    noticeTimer.current = window.setTimeout(() => setNotice(null), ms);
  }, []);

  // --- language / direction -------------------------------------------------
  useEffect(() => {
    document.documentElement.lang = lang;
    document.documentElement.dir = lang === "ar" ? "rtl" : "ltr";
    localStorage.setItem(LANG_KEY, lang);
  }, [lang]);

  const toggleLang = useCallback(() => {
    const next: Lang = langRef.current === "ar" ? "en" : "ar";
    setLang(next);
    setUserSettings((prev) => (prev ? { ...prev, language: next } : prev));
    updateSettings({ language: next }).catch(() => {});
  }, []);

  // --- voice ----------------------------------------------------------------
  const sendMessageRef = useRef<(text: string) => boolean>(() => false);
  const [voiceService, setVoiceService] = useState<VoiceServiceStatus | null>(null);
  /** True while a spoken reply is playing (auto-speak or read-aloud). */
  const [isSpeakingReply, setIsSpeakingReply] = useState(false);
  const speakingTimerRef = useRef<number | undefined>(undefined);
  /** Transcribed text shown in the box briefly before it auto-sends. */
  const [pendingTranscript, setPendingTranscript] = useState<string | null>(null);
  const transcriptTimerRef = useRef<number | undefined>(undefined);
  /** Voice-model download progress from health, shown non-blocking. */
  const [sttDownload, setSttDownload] = useState<SttStatus | null>(null);

  const refreshVoiceService = useCallback(() => {
    fetchVoiceServiceStatus()
      .then(setVoiceService)
      .catch(() => setVoiceService(null)); // unknown, not "unavailable"
  }, []);

  const cancelPendingTranscript = useCallback(() => {
    if (transcriptTimerRef.current) window.clearTimeout(transcriptTimerRef.current);
    transcriptTimerRef.current = undefined;
    setPendingTranscript(null);
  }, []);

  const handleTranscription = useCallback(
    (text: string) => {
      const trimmed = text.trim();
      if (!trimmed) return;
      // Show the transcribed text in the box first so the user sees
      // exactly what was heard; it auto-sends after a short beat unless
      // they start editing (editing cancels the auto-send).
      cancelPendingTranscript();
      setInput(trimmed);
      setPendingTranscript(trimmed);
      nearBottomRef.current = true;
      transcriptTimerRef.current = window.setTimeout(() => {
        transcriptTimerRef.current = undefined;
        setPendingTranscript(null);
        setInput((current) => (current === trimmed ? "" : current));
        if (!sendMessageRef.current(trimmed)) {
          showNotice(STRINGS[langRef.current].coreOfflineQueued, "warn", 7000);
        }
      }, 900);
    },
    [showNotice, cancelPendingTranscript]
  );

  const handleVoiceNoticeKind = useCallback(
    (kind: VoiceNoticeKind, message: string) => {
      const s = STRINGS[langRef.current];
      // Raw core/engine messages are developer detail; everyone else
      // gets a clear sentence in their language.
      const detail = developerModeRef.current && message ? `: ${message}` : "";
      if (kind === "empty") showNotice(s.emptyTranscription, "warn");
      else if (kind === "too_short") showNotice(s.tooShort, "warn");
      else if (kind === "mic_denied") showNotice(s.micDenied, "warn", 6000);
      else if (kind === "mic_not_found") showNotice(s.micNotFound, "warn", 6000);
      else if (kind === "mic_busy") showNotice(s.micBusy, "warn", 6000);
      else if (kind === "mic_unsupported") showNotice(s.micUnsupported, "warn", 6000);
      else showNotice(`${s.transcribeFailed}${detail}`, "warn", 7000);
      refreshVoiceService();
    },
    [showNotice, refreshVoiceService]
  );

  const {
    isRecording,
    isTranscribing,
    isSpeaking,
    audioLevel,
    isHandsFree,
    startRecording,
    stopRecording,
    cancelRecording,
    toggleHandsFree,
    setHandsFreePaused,
  } = useMicrophoneCapture(handleTranscription, {
    silenceThreshold: 0.012,
    silenceDurationMs: 650,
    minSpeechDurationMs: 300,
    maxDurationMs: 8000,
    initialHandsFree: localStorage.getItem("aegis_hands_free") === "true",
    onNoticeKind: handleVoiceNoticeKind,
  });

  const handleWakeWordTriggered = useCallback(() => {
    showNotice(STRINGS[langRef.current].wakeTriggered);
    startRecording();
  }, [showNotice, startRecording]);

  // --- core channel -----------------------------------------------------------
  const [activeReminders, setActiveReminders] = useState<ReminderItem[]>([]);
  const [firingReminder, setFiringReminder] = useState<ReminderItem | null>(null);

  const handleReminderAlert = useCallback((rem: ReminderItem) => {
    setFiringReminder(rem);
    fetchReminders().then(setActiveReminders).catch(() => {});
  }, []);

  /**
   * Speak a reply and show the "speaking" state while it plays. The core
   * endpoint may return when playback starts or when it ends, so the
   * indicator also self-clears after a generous estimate — it never
   * sticks forever, and a core "speaking" status keeps it honest too.
   */
  const speakWithIndicator = useCallback(async (text: string): Promise<boolean> => {
    const trimmed = text.trim();
    if (!trimmed) return false;
    setIsSpeakingReply(true);
    if (speakingTimerRef.current) window.clearTimeout(speakingTimerRef.current);
    const estimateMs = Math.min(60_000, Math.max(2500, trimmed.length * 90));
    speakingTimerRef.current = window.setTimeout(
      () => setIsSpeakingReply(false),
      estimateMs
    );
    try {
      const ok = await triggerVoiceSpeech(trimmed);
      if (!ok) setIsSpeakingReply(false);
      return ok;
    } catch {
      setIsSpeakingReply(false);
      return false;
    }
  }, []);

  const handleStreamFinished = useCallback(
    (fullText: string) => {
      if (userSettings?.auto_speak && fullText.trim()) {
        speakWithIndicator(fullText).catch(() => {});
      }
    },
    [userSettings, speakWithIndicator]
  );

  const {
    messages,
    activeTools,
    isStreaming,
    isBusy,
    isConnected,
    connectionState,
    agentStatus,
    pendingConfirmation,
    sendMessage,
    cancel,
    confirmPending,
    dismissConfirmation,
    clearMessages,
    loadConversation,
    lastUiAction,
  } = useAegisWebSocket(
    sessionId,
    handleStreamFinished,
    handleReminderAlert,
    handleWakeWordTriggered
  );

  const sendAndReport = useCallback(
    (text: string) => {
      const delivered = sendMessage(text);
      if (!delivered) showNotice(STRINGS[langRef.current].coreOfflineQueued, "warn", 7000);
      return delivered;
    },
    [sendMessage, showNotice]
  );
  sendMessageRef.current = sendAndReport;

  useEffect(() => {
    setHandsFreePaused(isBusy || isTranscribing);
  }, [isBusy, isTranscribing, setHandsFreePaused]);

  useEffect(() => {
    localStorage.setItem("aegis_hands_free", isHandsFree ? "true" : "false");
  }, [isHandsFree]);

  // --- core / system state ----------------------------------------------------
  const [telemetry, setTelemetry] = useState<SystemTelemetry | null>(null);
  const [runtimeStatus, setRuntimeStatus] = useState<AIRuntimeStatus | null>(null);
  const [wakeWordStatus, setWakeWordStatus] = useState<WakeWordStatus | null>(null);
  const [isPinned, setIsPinned] = useState(false);
  const [isMaximized, setIsMaximized] = useState(false);
  const [coreVersion, setCoreVersion] = useState("");
  const [isDragging, setIsDragging] = useState(false);
  const [activeDocument, setActiveDocument] = useState<DocumentItem | null>(null);
  const [isUploadingDoc, setIsUploadingDoc] = useState(false);
  const fileInputRef = useRef<HTMLInputElement>(null);
  const textInputRef = useRef<HTMLTextAreaElement>(null);
  const scrollRef = useRef<HTMLDivElement>(null);
  const pttActiveRef = useRef(false);

  const refreshTelemetry = useCallback(() => {
    fetchSystemStatus()
      .then((res) => {
        setTelemetry(res.telemetry);
        setRuntimeStatus(res.ai_runtime);
        if (res.version) setCoreVersion(res.version);
        fetchWakeWordStatus().then(setWakeWordStatus).catch(() => {});
      })
      .catch(() => {});
  }, []);

  useEffect(() => {
    refreshTelemetry();
    refreshVoiceService();
    fetchSettings()
      .then((settings) => {
        setUserSettings(settings);
        // First run with no saved UI language: follow the core setting.
        if (!localStorage.getItem(LANG_KEY) && (settings.language === "ar" || settings.language === "en")) {
          setLang(settings.language);
        }
      })
      .catch(() => {});
  }, [refreshTelemetry, refreshVoiceService]);

  useEffect(() => {
    if (isConnected) {
      refreshVoiceService();
      fetchHealth()
        .then((h) => {
          if (h.version) setCoreVersion(h.version);
          setSttDownload(h.stt_status?.downloading ? h.stt_status : null);
        })
        .catch(() => {});
    }
  }, [isConnected, refreshVoiceService]);

  // While the voice model downloads, keep its progress fresh in a calm,
  // non-blocking banner — typing and everything else keep working.
  useEffect(() => {
    if (!sttDownload) return;
    const timer = window.setInterval(() => {
      fetchHealth()
        .then((h) => {
          if (h.stt_status?.downloading) {
            setSttDownload(h.stt_status);
          } else {
            setSttDownload(null);
            refreshVoiceService();
          }
        })
        .catch(() => {});
    }, 4000);
    return () => window.clearInterval(timer);
  }, [sttDownload !== null, refreshVoiceService]); // eslint-disable-line react-hooks/exhaustive-deps

  // --- conversation history (local to this device) --------------------------
  const sessionsRef = useRef(sessions);
  sessionsRef.current = sessions;
  const restoredRef = useRef(false);

  // Restore the last open conversation once, on first mount.
  useEffect(() => {
    if (restoredRef.current) return;
    restoredRef.current = true;
    const stored = loadSessions().find((s) => s.id === sessionId);
    if (stored && stored.messages.length > 0) loadConversation(stored.messages);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    saveCurrentSessionId(sessionId);
  }, [sessionId]);

  useEffect(() => {
    // Persist the visible conversation. An empty view never deletes the
    // stored copy here (that would race the restore above); explicit
    // clear/delete actions remove it themselves.
    if (messages.length === 0) return;
    setSessions((prev) => saveSession(prev, sessionId, messages));
  }, [messages, sessionId]);

  const startNewChat = useCallback(() => {
    cancelPendingTranscript();
    setShowHistory(false);
    setInput("");
    loadConversation([]);
    setSessionId(newSessionId());
    nearBottomRef.current = true;
    textInputRef.current?.focus();
  }, [cancelPendingTranscript, loadConversation]);

  const openSession = useCallback(
    (session: StoredSession) => {
      cancelPendingTranscript();
      setShowHistory(false);
      setInput("");
      loadConversation(session.messages);
      setSessionId(session.id);
      nearBottomRef.current = true;
    },
    [cancelPendingTranscript, loadConversation]
  );

  const handleDeleteSession = useCallback(
    (id: string) => {
      setSessions((prev) => deleteSession(prev, id));
      if (id === sessionId) {
        loadConversation([]);
        setSessionId(newSessionId());
      }
    },
    [sessionId, loadConversation]
  );

  // Core-driven UI actions («افتح لي محادثة جديدة» etc.)
  const uiActionAtRef = useRef(0);
  useEffect(() => {
    if (!lastUiAction || lastUiAction.at === uiActionAtRef.current) return;
    uiActionAtRef.current = lastUiAction.at;
    if (lastUiAction.action === "new_chat") startNewChat();
    if (lastUiAction.action === "clear_chat") clearMessages();
  }, [lastUiAction, startNewChat, clearMessages]);

  const clearCurrentChat = useCallback(() => {
    clearMessages();
    setSessions((prev) => deleteSession(prev, sessionId));
  }, [clearMessages, sessionId]);

  // Reminders
  useEffect(() => {
    const update = () => fetchReminders("active").then(setActiveReminders).catch(() => {});
    update();
    const interval = setInterval(update, 10000);
    return () => clearInterval(interval);
  }, []);

  useEffect(() => {
    if (activeReminders.length === 0) return;
    const tick = setInterval(() => {
      setActiveReminders((prev) =>
        prev
          .map((r) => ({
            ...r,
            remaining_seconds: Math.max(0, Math.floor(r.due_timestamp - Date.now() / 1000)),
          }))
          .filter((r) => (r.remaining_seconds ?? 0) > 0)
      );
    }, 1000);
    return () => clearInterval(tick);
  }, [activeReminders.length]);

  // Auto-scroll only when the user is already near the bottom.
  useEffect(() => {
    const el = scrollRef.current;
    if (el && nearBottomRef.current) el.scrollTop = el.scrollHeight;
  }, [messages, activeTools, pendingConfirmation]);

  // --- window bridges -----------------------------------------------------------
  // The shell window is frameless + transparent (decorations:false), so
  // the OS gives us no title bar and no resize border: dragging, edge
  // resizing, maximize/restore and geometry persistence are all done
  // here through the Tauri window API (capabilities in
  // src-tauri/capabilities/default.json).
  interface TauriWindowHandle {
    startDragging: () => Promise<void>;
    startResizeDragging: (direction: string) => Promise<void>;
    minimize: () => Promise<void>;
    toggleMaximize: () => Promise<void>;
    isMaximized: () => Promise<boolean>;
    setSize: (size: unknown) => Promise<void>;
    setPosition: (position: unknown) => Promise<void>;
    outerSize: () => Promise<{ width: number; height: number }>;
    outerPosition: () => Promise<{ x: number; y: number }>;
    scaleFactor: () => Promise<number>;
    onMoved: (cb: () => void) => Promise<() => void>;
    onResized: (cb: () => void) => Promise<() => void>;
  }
  const getTauriWindow = useCallback((): TauriWindowHandle | null => {
    const tauri = (window as unknown as {
      __TAURI__?: { window?: { getCurrentWindow?: () => TauriWindowHandle } };
    }).__TAURI__;
    try {
      return tauri?.window?.getCurrentWindow?.() ?? null;
    } catch {
      return null;
    }
  }, []);

  const tauriInvoke = (cmd: string, args?: Record<string, unknown>) => {
    const tauri = (window as unknown as {
      __TAURI__?: { core?: { invoke?: (c: string, a?: Record<string, unknown>) => Promise<unknown> } };
    }).__TAURI__;
    return tauri?.core?.invoke ? tauri.core.invoke(cmd, args) : null;
  };

  const startWindowDrag = useCallback(
    (e: React.MouseEvent) => {
      if (e.button !== 0) return;
      const target = e.target as HTMLElement;
      if (target.closest("button, input, textarea, select, a, [data-no-drag]")) return;
      getTauriWindow()?.startDragging().catch(() => {});
    },
    [getTauriWindow]
  );

  const startWindowResize = useCallback(
    (direction: string) => (e: React.MouseEvent) => {
      if (e.button !== 0) return;
      e.preventDefault();
      e.stopPropagation();
      getTauriWindow()?.startResizeDragging(direction).catch(() => {});
    },
    [getTauriWindow]
  );

  const handleToggleMaximize = useCallback(async () => {
    const win = getTauriWindow();
    if (!win) return;
    try {
      await win.toggleMaximize();
      setIsMaximized(await win.isMaximized());
    } catch {
      /* shell without window permissions — leave state as-is */
    }
  }, [getTauriWindow]);

  // Restore saved window position/size, then keep them saved as the
  // user moves/resizes. Logical units, clamped to the conf limits.
  useEffect(() => {
    const win = getTauriWindow();
    if (!win) return;
    let disposed = false;
    const unlisteners: Array<() => void> = [];
    const GEOMETRY_KEY = "aegis_window_geometry";
    const clamp = (v: number, lo: number, hi: number) =>
      Math.min(hi, Math.max(lo, Math.round(v)));

    const logical = (kind: "size" | "position", a: number, b: number) => {
      const tauri = (window as unknown as {
        __TAURI__?: {
          window?: Record<string, new (a: number, b: number) => unknown>;
          dpi?: Record<string, new (a: number, b: number) => unknown>;
        };
      }).__TAURI__;
      const Ctor =
        kind === "size"
          ? tauri?.window?.LogicalSize || tauri?.dpi?.LogicalSize
          : tauri?.window?.LogicalPosition || tauri?.dpi?.LogicalPosition;
      return Ctor ? new Ctor(a, b) : null;
    };

    (async () => {
      try {
        const raw = localStorage.getItem(GEOMETRY_KEY);
        if (raw) {
          const g = JSON.parse(raw) as {
            width?: number;
            height?: number;
            x?: number;
            y?: number;
          };
          if (g.width && g.height) {
            const size = logical(
              "size",
              clamp(g.width, 420, 1600),
              clamp(g.height, 480, 1200)
            );
            if (size) await win.setSize(size);
          }
          if (
            typeof g.x === "number" &&
            typeof g.y === "number" &&
            Number.isFinite(g.x) &&
            Number.isFinite(g.y) &&
            Math.abs(g.x) < 10000 &&
            Math.abs(g.y) < 10000
          ) {
            const pos = logical("position", Math.round(g.x), Math.round(g.y));
            if (pos) await win.setPosition(pos);
          }
        }
        if (!disposed) setIsMaximized(await win.isMaximized().catch(() => false));
      } catch {
        /* first run or no saved geometry */
      }

      let saveTimer: number | undefined;
      const scheduleSave = () => {
        if (saveTimer) window.clearTimeout(saveTimer);
        saveTimer = window.setTimeout(async () => {
          try {
            if (await win.isMaximized()) return; // keep pre-maximize geometry
            const [size, pos, scale] = await Promise.all([
              win.outerSize(),
              win.outerPosition(),
              win.scaleFactor().catch(() => 1),
            ]);
            const s = scale || 1;
            localStorage.setItem(
              GEOMETRY_KEY,
              JSON.stringify({
                width: clamp(size.width / s, 420, 1600),
                height: clamp(size.height / s, 480, 1200),
                x: Math.round(pos.x / s),
                y: Math.round(pos.y / s),
              })
            );
          } catch {
            /* geometry persistence is best-effort */
          }
        }, 400);
      };
      const refreshMaximized = () => {
        win.isMaximized().then((m) => !disposed && setIsMaximized(m)).catch(() => {});
        scheduleSave();
      };
      try {
        unlisteners.push(await win.onMoved(scheduleSave));
        unlisteners.push(await win.onResized(refreshMaximized));
      } catch {
        /* events unavailable — drag/resize still work */
      }
    })();

    return () => {
      disposed = true;
      unlisteners.forEach((u) => {
        try {
          u();
        } catch {
          /* ignore */
        }
      });
    };
  }, [getTauriWindow]);

  const dismissOverlay = useCallback(() => {
    const result = tauriInvoke("hide_overlay_command");
    if (result) {
      result.catch(() => {});
      return;
    }
    // @ts-expect-error pywebview JS bridge (legacy Windows shell)
    if (window.pywebview?.api?.hide) {
      // @ts-expect-error pywebview JS bridge
      window.pywebview.api.hide();
    } else {
      fetch("http://127.0.0.1:8420/api/desktop/hide", { method: "POST" }).catch(() => {});
    }
  }, []);

  const handleTogglePin = async () => {
    const next = !isPinned;
    const result = tauriInvoke("set_always_on_top", { enabled: next });
    if (result) {
      try {
        setIsPinned(Boolean(await result));
        return;
      } catch {
        /* fall through to legacy bridge */
      }
    }
    // @ts-expect-error pywebview JS bridge (legacy Windows shell)
    if (window.pywebview?.api?.toggle_on_top) {
      // @ts-expect-error pywebview JS bridge
      setIsPinned(await window.pywebview.api.toggle_on_top());
    }
  };

  const handleMinimize = () => {
    const result = tauriInvoke("minimize_overlay_command");
    if (result) result.catch(() => dismissOverlay());
    else dismissOverlay();
  };

  // --- actions ------------------------------------------------------------------
  const handleSend = useCallback(() => {
    const trimmed = input.trim();
    if (!trimmed || isBusy || pendingConfirmation) return;
    cancelPendingTranscript();
    let query = trimmed;
    if (activeDocument && !/(?:مستند|ملف|document|file)/i.test(query)) {
      query = langRef.current === "ar" ? `ابحث في المستند عن: ${query}` : `Search the document for: ${query}`;
    }
    sendAndReport(query);
    setInput("");
    if (textInputRef.current) textInputRef.current.style.height = "auto";
    nearBottomRef.current = true;
  }, [input, isBusy, pendingConfirmation, activeDocument, sendAndReport, cancelPendingTranscript]);

  const quickSend = useCallback(
    (command: string) => {
      if (isBusy) return;
      nearBottomRef.current = true;
      sendAndReport(command);
    },
    [isBusy, sendAndReport]
  );

  const handleSpeak = async (text: string) => {
    const ok = await speakWithIndicator(text);
    if (!ok) showNotice(t.speakFailed, "warn", 6000);
  };

  const handleFileUpload = async (file: File) => {
    try {
      setIsUploadingDoc(true);
      setActiveDocument(await uploadDocument(file));
    } catch (err) {
      showNotice(
        `${t.errorPrefix}: ${err instanceof Error ? err.message : String(err)}`,
        "warn",
        6000
      );
    } finally {
      setIsUploadingDoc(false);
    }
  };

  const handleToggleWakeWord = async () => {
    try {
      const status = await toggleWakeWord();
      setWakeWordStatus(status);
      showNotice(
        status.is_running
          ? lang === "ar"
            ? `كلمة النداء مفعّلة الآن (${status.active_model.replace(/_/g, " ")}) — النداء بالعربية غير متاح حالياً.`
            : `Wake word is on (${status.active_model.replace(/_/g, " ")}).`
          : lang === "ar"
            ? "أُوقفت كلمة النداء."
            : "Wake word is off.",
        "info",
        5000
      );
    } catch {
      showNotice(t.voiceCheckFailed, "warn");
    }
  };

  const handleMediaAction = (action: "play_pause" | "next" | "previous") => {
    controlMedia(action).catch(() => {});
  };

  // --- push-to-talk ---------------------------------------------------------------
  const startPushToTalk = useCallback(() => {
    if (pttActiveRef.current || isRecording || isTranscribing || isBusy) return;
    if (voiceService && !voiceService.stt.available) {
      const reason =
        developerMode && voiceService.stt.reason ? `: ${voiceService.stt.reason}` : "";
      showNotice(
        sttDownload
          ? `${t.sttDownloading} — ${t.sttDownloadingHint}`
          : `${t.voiceUnavailable}${reason}`,
        "warn",
        7000
      );
      refreshVoiceService();
      return;
    }
    pttActiveRef.current = true;
    startRecording({ pushToTalk: true });
  }, [isRecording, isTranscribing, isBusy, voiceService, developerMode, sttDownload, showNotice, t, refreshVoiceService, startRecording]);

  const stopPushToTalk = useCallback(() => {
    if (!pttActiveRef.current) return;
    pttActiveRef.current = false;
    stopRecording();
  }, [stopRecording]);

  // --- keyboard -------------------------------------------------------------------
  useEffect(() => {
    const isTypingTarget = (target: EventTarget | null) => {
      const el = target as HTMLElement | null;
      return Boolean(
        el && (el.tagName === "INPUT" || el.tagName === "TEXTAREA" || el.isContentEditable)
      );
    };

    const onKeyDown = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        cancelPendingTranscript();
        textInputRef.current?.focus();
        textInputRef.current?.select();
        return;
      }
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "h") {
        e.preventDefault();
        setShowHistory((v) => !v);
        return;
      }
      if (e.key === "Escape") {
        e.preventDefault();
        if (menuOpen) setMenuOpen(false);
        else if (showHistory) setShowHistory(false);
        else if (pendingTranscript) cancelPendingTranscript();
        else if (showMemory) setShowMemory(false);
        else if (showOnboarding) closeOnboarding();
        else if (isRecording) {
          pttActiveRef.current = false;
          cancelRecording();
        } else if (pendingConfirmation) dismissConfirmation();
        else if (isBusy) cancel();
        else dismissOverlay();
        return;
      }
      // Hold Space to talk — only outside text fields and panels.
      if (
        e.code === "Space" &&
        !e.repeat &&
        !isTypingTarget(e.target) &&
        !isSettingsOpen &&
        !showMemory &&
        !showHistory &&
        !showOnboarding &&
        !showTelemetry
      ) {
        e.preventDefault();
        startPushToTalk();
      }
    };
    const onKeyUp = (e: KeyboardEvent) => {
      if (e.code === "Space" && pttActiveRef.current) {
        e.preventDefault();
        stopPushToTalk();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    window.addEventListener("keyup", onKeyUp);
    return () => {
      window.removeEventListener("keydown", onKeyDown);
      window.removeEventListener("keyup", onKeyUp);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [
    menuOpen,
    showMemory,
    showHistory,
    pendingTranscript,
    cancelPendingTranscript,
    showOnboarding,
    showTelemetry,
    isSettingsOpen,
    isRecording,
    isBusy,
    pendingConfirmation,
    cancel,
    cancelRecording,
    dismissConfirmation,
    dismissOverlay,
    startPushToTalk,
    stopPushToTalk,
  ]);

  const closeOnboarding = useCallback(() => {
    localStorage.setItem(ONBOARDED_KEY, "true");
    setShowOnboarding(false);
    textInputRef.current?.focus();
  }, []);

  // --- theme (dark / light / oled / follow system) ------------------------------
  const [systemPrefersLight, setSystemPrefersLight] = useState(
    () =>
      typeof window !== "undefined" &&
      window.matchMedia?.("(prefers-color-scheme: light)").matches
  );
  useEffect(() => {
    const mq = window.matchMedia?.("(prefers-color-scheme: light)");
    if (!mq) return;
    const onChange = (e: MediaQueryListEvent) => setSystemPrefersLight(e.matches);
    mq.addEventListener?.("change", onChange);
    return () => mq.removeEventListener?.("change", onChange);
  }, []);
  const themeClass =
    userSettings?.theme === "oled"
      ? "theme-oled"
      : userSettings?.theme === "light" ||
          (userSettings?.theme === "system" && systemPrefersLight)
        ? "theme-light"
        : "";

  // --- derived display state -------------------------------------------------------
  const speakingNow = isSpeakingReply || agentStatus.state === "speaking";
  const visualState: AgentState = isRecording
    ? "listening"
    : isTranscribing
      ? "thinking"
      : speakingNow
        ? "speaking"
        : agentStatus.state;
  const coreLabel = lang === "ar" ? agentStatus.labelAr : agentStatus.labelEn;
  const statusLabel = isTranscribing
    ? t.transcribing
    : isRecording
      ? t.listening
      : speakingNow
        ? t.speaking
        : coreLabel || t[visualState];
  const connectionLabel =
    connectionState === "connected"
      ? t.connected
      : connectionState === "connecting"
        ? t.connecting
        : t.disconnected;
  const sttUnavailable = Boolean(voiceService && !voiceService.stt.available);

  const formatLatency = (ms: number) =>
    ms >= 1000 ? `${(ms / 1000).toFixed(1)}${t.seconds}` : `${Math.round(ms)}ms`;

  const formatCountdown = (secs: number) =>
    `${Math.floor(secs / 60).toString().padStart(2, "0")}:${(secs % 60)
      .toString()
      .padStart(2, "0")}`;

  const defaultQuickActions = [
    {
      id: "screen",
      icon: <Eye className="w-3.5 h-3.5 text-sky-400" />,
      label: t.screenQuestion,
      command: t.screenQuestionCmd,
    },
    {
      id: "shot",
      icon: <Camera className="w-3.5 h-3.5 text-amber-400" />,
      label: lang === "ar" ? "لقطة شاشة" : "Screenshot",
      command: lang === "ar" ? "صور الشاشة" : "Take a screenshot",
    },
    {
      id: "timer",
      icon: <Timer className="w-3.5 h-3.5 text-emerald-400" />,
      label: lang === "ar" ? "مؤقّت 5 دقائق" : "5-min timer",
      command: lang === "ar" ? "اضبط مؤقت 5 دقائق" : "Set a 5 minute timer",
    },
    {
      id: "clipboard",
      icon: <Clipboard className="w-3.5 h-3.5 text-violet-400" />,
      label: lang === "ar" ? "اقرأ الحافظة" : "Read clipboard",
      command: lang === "ar" ? "اقرأ الحافظة" : "Read my clipboard",
    },
  ];

  // Quick actions edited in Settings are the ones shown here — the
  // defaults only appear until the core returns the user's own list.
  const quickActionIcon = (icon: string) => {
    const cls = "w-3.5 h-3.5";
    switch (icon) {
      case "camera":
        return <Camera className={`${cls} text-amber-400`} />;
      case "clipboard":
        return <Clipboard className={`${cls} text-violet-400`} />;
      case "volume":
        return <Volume2 className={`${cls} text-emerald-400`} />;
      case "terminal":
        return <Activity className={`${cls} text-cyan-400`} />;
      case "layers":
        return <Sparkles className={`${cls} text-indigo-400`} />;
      case "app":
        return <Bot className={`${cls} text-emerald-400`} />;
      default:
        return <Eye className={`${cls} text-sky-400`} />;
    }
  };
  const configuredQuickActions = (userSettings?.quick_actions || [])
    .filter((a) => a.enabled)
    .map((a) => ({
      id: a.id,
      icon: quickActionIcon(a.icon),
      label: lang === "ar" ? a.title_ar || a.title : a.title || a.title_ar,
      command: a.command,
    }));
  // Respect an explicitly configured list even when all are disabled
  // (empty row), instead of resurrecting defaults (v2.2.0).
  const quickActions = Array.isArray(userSettings?.quick_actions)
    ? configuredQuickActions
    : defaultQuickActions;

  const iconBtn =
    "p-2 rounded-xl text-slate-400 hover:text-slate-100 hover:bg-slate-800/80 transition shrink-0";
  const menuItem =
    "w-full flex items-center gap-2.5 px-3 py-2 rounded-xl text-[13px] text-slate-200 hover:bg-slate-800 transition text-start";

  return (
    <div className="w-full h-full p-2.5" dir={lang === "ar" ? "rtl" : "ltr"}>
      <div
        onDragOver={(e) => {
          e.preventDefault();
          setIsDragging(true);
        }}
        onDragLeave={(e) => {
          if (!e.currentTarget.contains(e.relatedTarget as Node)) setIsDragging(false);
        }}
        onDrop={(e) => {
          e.preventDefault();
          setIsDragging(false);
          if (e.dataTransfer.files.length > 0) handleFileUpload(e.dataTransfer.files[0]);
        }}
        className={`aegis-glass relative w-full h-full flex flex-col rounded-[26px] overflow-hidden select-none ${themeClass}`}
      >
        {/* Reminder alert */}
        {firingReminder && (
          <div className="aegis-rise absolute top-3 inset-x-3 z-50 p-3.5 rounded-2xl bg-gradient-to-l from-amber-600/95 to-rose-600/95 text-white shadow-2xl border border-amber-300/40 backdrop-blur-md flex items-center justify-between gap-3">
            <div className="flex items-center gap-3 min-w-0">
              <div className="w-9 h-9 rounded-xl bg-white/20 flex items-center justify-center shrink-0">
                <Bell className="w-5 h-5 animate-bounce" />
              </div>
              <div className="min-w-0">
                <div className="text-[11px] font-bold text-amber-100">
                  {firingReminder.remind_type === "timer" ? t.timer : t.reminder}
                </div>
                <div className="text-sm font-bold truncate">{firingReminder.title}</div>
              </div>
            </div>
            <button
              onClick={() => setFiringReminder(null)}
              className="px-3 py-1.5 rounded-xl bg-white text-slate-900 font-bold text-xs hover:bg-amber-100 transition shrink-0"
            >
              {t.dismiss}
            </button>
          </div>
        )}

        {/* Drag & drop */}
        {isDragging && (
          <div className="absolute inset-0 z-50 bg-slate-950/85 backdrop-blur-md flex flex-col items-center justify-center border-2 border-dashed border-sky-400/70 m-2 rounded-3xl pointer-events-none">
            <FileText className="w-10 h-10 text-sky-400 animate-pulse mb-3" />
            <div className="text-base font-semibold text-white">{t.dropDoc}</div>
            <div className="text-xs text-slate-400 mt-1">{t.dropDocHint}</div>
          </div>
        )}

        {/* Header — the drag region for the frameless window */}
        <header
          data-tauri-drag-region
          onMouseDown={startWindowDrag}
          onDoubleClick={(e) => {
            if (!(e.target as HTMLElement).closest("button, input, textarea, a")) {
              handleToggleMaximize();
            }
          }}
          className="pywebview-drag-region flex items-center gap-2 px-4 pt-3 pb-2.5 shrink-0 cursor-move"
          title={lang === "ar" ? "اسحب لتحريك النافذة — نقرتان للتكبير/الاستعادة" : "Drag to move — double-click to maximize/restore"}
        >
          <div data-tauri-drag-region className="relative shrink-0">
            <div className="w-9 h-9 rounded-2xl bg-gradient-to-tr from-sky-600 to-cyan-400 flex items-center justify-center shadow-md shadow-sky-500/25">
              <Sparkles className="w-[18px] h-[18px] text-slate-950" />
            </div>
            <span
              className={`absolute -bottom-0.5 -end-0.5 w-2.5 h-2.5 rounded-full border-2 border-[#0b1220] ${
                isConnected ? "bg-emerald-400" : "bg-rose-400"
              }`}
              title={connectionLabel}
            />
          </div>
          <div data-tauri-drag-region className="min-w-0 leading-tight">
            <div data-tauri-drag-region className="flex items-center gap-1.5">
              <h1 data-tauri-drag-region className="font-bold text-sm text-slate-50 whitespace-nowrap">{t.appName}</h1>
              {coreVersion && (
                <span
                  dir="ltr"
                  className="text-[10px] font-mono px-1.5 py-px rounded-md bg-slate-800/80 text-slate-400 border border-slate-700/60"
                  title={t.version}
                >
                  v{coreVersion}
                </span>
              )}
            </div>
            <div
              className={`text-[11px] truncate ${
                isConnected ? "text-slate-500" : "text-amber-400"
              }`}
            >
              {connectionLabel}
            </div>
          </div>

          {/* Live agent state */}
          <div className="ms-2 flex items-center gap-2 px-3 py-1.5 rounded-full bg-slate-900/60 border border-slate-700/50 min-w-0">
            <span
              className={`w-2 h-2 rounded-full shrink-0 ${STATE_DOT[visualState]} ${
                visualState !== "idle" ? "aegis-dot-pulse" : ""
              }`}
            />
            <AudioWaveform
              isActive={visualState !== "idle"}
              level={isRecording ? audioLevel : undefined}
              tone={
                visualState === "listening"
                  ? "rose"
                  : visualState === "thinking"
                    ? "amber"
                    : visualState === "speaking"
                      ? "violet"
                      : "sky"
              }
            />
            <span className="text-xs text-slate-200 whitespace-nowrap truncate max-w-[150px]">
              {statusLabel}
            </span>
          </div>

          <div className="flex-1" />

          <div className="flex items-center gap-0.5 shrink-0" onMouseDown={(e) => e.stopPropagation()}>
            <button
              onClick={toggleLang}
              className="flex items-center gap-1 px-2 py-1.5 rounded-xl text-xs font-semibold text-slate-300 hover:text-white hover:bg-slate-800/80 transition"
              title={lang === "ar" ? "Switch to English" : "التبديل إلى العربية"}
            >
              <Languages className="w-4 h-4" />
              {t.langToggle}
            </button>
            <button onClick={startNewChat} className={iconBtn} title={t.newChat}>
              <SquarePen className="w-4 h-4" />
            </button>
            <button
              onClick={() => setShowHistory(true)}
              className={iconBtn}
              title={`${t.history} (Ctrl+H)`}
            >
              <History className="w-4 h-4" />
            </button>
            <button onClick={() => setShowMemory(true)} className={iconBtn} title={t.memory}>
              <Brain className="w-4 h-4" />
            </button>
            <button onClick={() => setShowOnboarding(true)} className={iconBtn} title={t.help}>
              <Info className="w-4 h-4" />
            </button>
            <button onClick={() => setIsSettingsOpen(true)} className={iconBtn} title={t.settings}>
              <SettingsIcon className="w-4 h-4" />
            </button>
            <div className="relative">
              <button
                onClick={() => setMenuOpen((v) => !v)}
                className={iconBtn}
                title={t.more}
                aria-expanded={menuOpen}
              >
                <Ellipsis className="w-4 h-4" />
              </button>
              {menuOpen && (
                <>
                  <div className="fixed inset-0 z-30" onClick={() => setMenuOpen(false)} />
                  <div className="aegis-rise absolute end-0 top-full mt-1.5 z-40 w-60 p-1.5 rounded-2xl bg-[#0e1626] border border-slate-700/60 shadow-2xl">
                    <button
                      className={menuItem}
                      onClick={() => {
                        handleToggleWakeWord();
                      }}
                    >
                      <Radio
                        className={`w-4 h-4 ${wakeWordStatus?.is_running ? "text-cyan-400 animate-pulse" : "text-slate-500"}`}
                      />
                      <span className="flex-1">{t.wakeWord}</span>
                      <span className="text-[11px] text-slate-500">
                        {wakeWordStatus?.is_running
                          ? developerMode
                            ? wakeWordStatus.active_model.replace(/_/g, " ")
                            : t.available
                          : t.unavailable}
                      </span>
                    </button>
                    <button className={menuItem} onClick={toggleHandsFree}>
                      <Headphones
                        className={`w-4 h-4 ${isHandsFree ? "text-emerald-400 animate-pulse" : "text-slate-500"}`}
                      />
                      <span className="flex-1">{t.handsFree}</span>
                      <span className="text-[11px] text-slate-500">
                        {isHandsFree ? t.available : t.unavailable}
                      </span>
                    </button>
                    <div className="flex items-center gap-1 px-2 py-1.5">
                      <span className="flex-1 text-[13px] text-slate-200 ps-1">
                        {lang === "ar" ? "الوسائط" : "Media"}
                      </span>
                      <button className={iconBtn} title={t.mediaPrev} onClick={() => handleMediaAction("previous")}>
                        <SkipBack className="w-4 h-4 rtl:-scale-x-100" />
                      </button>
                      <button className={iconBtn} title={t.mediaPlayPause} onClick={() => handleMediaAction("play_pause")}>
                        <Play className="w-4 h-4" />
                      </button>
                      <button className={iconBtn} title={t.mediaNext} onClick={() => handleMediaAction("next")}>
                        <SkipForward className="w-4 h-4 rtl:-scale-x-100" />
                      </button>
                    </div>
                    <button className={menuItem} onClick={handleTogglePin}>
                      {isPinned ? (
                        <Pin className="w-4 h-4 text-sky-400" />
                      ) : (
                        <PinOff className="w-4 h-4 text-slate-500" />
                      )}
                      {isPinned ? t.unpin : t.pin}
                    </button>
                    <button
                      className={menuItem}
                      onClick={() => {
                        setMenuOpen(false);
                        refreshTelemetry();
                        setShowTelemetry(true);
                      }}
                    >
                      <Activity className="w-4 h-4 text-slate-500" />
                      {t.telemetry}
                    </button>
                    <button
                      className={menuItem}
                      onClick={() => {
                        setMenuOpen(false);
                        clearCurrentChat();
                      }}
                    >
                      <Trash2 className="w-4 h-4 text-slate-500" />
                      {t.clearChat}
                    </button>
                  </div>
                </>
              )}
            </div>
            <button onClick={handleMinimize} className={iconBtn} title={t.minimize}>
              <Minus className="w-4 h-4" />
            </button>
            <button
              onClick={handleToggleMaximize}
              className={iconBtn}
              title={
                isMaximized
                  ? lang === "ar"
                    ? "استعادة الحجم"
                    : "Restore"
                  : lang === "ar"
                    ? "تكبير"
                    : "Maximize"
              }
            >
              {isMaximized ? <Minimize2 className="w-4 h-4" /> : <Maximize2 className="w-4 h-4" />}
            </button>
            <button
              onClick={dismissOverlay}
              className="p-2 rounded-xl text-slate-400 hover:text-rose-300 hover:bg-rose-500/15 transition shrink-0"
              title={t.close}
            >
              <X className="w-4 h-4" />
            </button>
          </div>
        </header>

        <ModelSetupBanner ollama={runtimeStatus?.ollama || null} onRefresh={refreshTelemetry} />

        {/* Messages */}
        <div
          ref={scrollRef}
          onScroll={(e) => {
            const el = e.currentTarget;
            nearBottomRef.current = el.scrollHeight - el.scrollTop - el.clientHeight < 90;
          }}
          className="flex-1 overflow-y-auto px-5 py-4 space-y-4"
        >
          {messages.length === 0 && (
            <div className="h-full flex flex-col items-center justify-center text-center px-6">
              <div className="w-14 h-14 rounded-3xl bg-sky-500/15 border border-sky-500/25 flex items-center justify-center text-sky-400 mb-3">
                <Bot className="w-7 h-7" />
              </div>
              <h3 className="font-semibold text-slate-100 text-[15px]">{t.emptyTitle}</h3>
              <p className="text-[13px] text-slate-400 leading-relaxed max-w-sm mt-1.5">
                {t.emptyBody}
              </p>
              <p className="text-[11px] text-slate-600 mt-3">{t.shortcutsBody}</p>
            </div>
          )}

          {messages.map((msg) => (
            <div
              key={msg.id}
              className={`aegis-rise flex gap-2.5 text-sm ${
                msg.role === "user" ? "justify-end" : "justify-start"
              }`}
            >
              {msg.role !== "user" && (
                <div
                  className={`w-7 h-7 rounded-xl flex items-center justify-center shrink-0 mt-0.5 ${
                    msg.isError
                      ? "bg-rose-500/20 text-rose-400"
                      : "bg-sky-500/20 text-sky-400"
                  }`}
                >
                  {msg.isError ? <AlertTriangle className="w-4 h-4" /> : <Bot className="w-4 h-4" />}
                </div>
              )}
              <div
                className={`max-w-[84%] px-4 py-3.5 shadow-sm leading-relaxed ${
                  msg.role === "user"
                    ? "bg-gradient-to-b from-sky-500 to-sky-600 text-white rounded-3xl rounded-ee-md"
                    : msg.isError
                      ? "bg-rose-950/50 border border-rose-500/35 text-rose-100 rounded-3xl rounded-es-md"
                      : "bg-slate-800/65 border border-slate-700/50 text-slate-100 rounded-3xl rounded-es-md"
                }`}
              >
                {msg.streaming && !msg.content ? (
                  <div className="flex items-center gap-2 py-1" aria-label={t.thinking}>
                    <span className="flex gap-1">
                      {[0, 1, 2].map((i) => (
                        <span
                          key={i}
                          className="w-1.5 h-1.5 rounded-full bg-sky-400 animate-bounce"
                          style={{ animationDelay: `${i * 160}ms` }}
                        />
                      ))}
                    </span>
                    <span className="text-xs text-slate-400">{t.thinking}</span>
                  </div>
                ) : (
                  <div className="select-text">
                    <MessageContent content={dedupBubbleContent(msg, activeTools, lang)} />
                    {msg.streaming && <span className="aegis-caret" aria-hidden="true" />}
                  </div>
                )}

                {msg.cancelled && (
                  <div className="mt-1.5 text-[11px] text-slate-400">{t.cancelled}</div>
                )}

                {msg.role === "assistant" && !msg.streaming && msg.content && !msg.isError && (
                  <div
                    className={`mt-2 flex items-center gap-2 text-[11px] text-slate-500 ${
                      developerMode ? "pt-2 border-t border-slate-700/40" : ""
                    }`}
                  >
                    {/* Technical meta (provider/model/timings) is developer-only. */}
                    {developerMode && msg.latencyMs !== undefined && (
                      <span title={t.latency} className="flex items-center gap-1">
                        <Clock className="w-3 h-3" />
                        {formatLatency(msg.latencyMs)}
                        {msg.firstTokenMs !== undefined &&
                          ` · ${t.firstToken} ${formatLatency(msg.firstTokenMs)}`}
                      </span>
                    )}
                    {developerMode && (msg.provider || msg.model) && (
                      <span dir="ltr" className="font-mono truncate max-w-[160px]">
                        {[msg.provider, msg.model].filter(Boolean).join(" · ")}
                      </span>
                    )}
                    <span className="flex-1" />
                    <button
                      onClick={() => handleSpeak(msg.content)}
                      className="p-1 rounded-md hover:text-sky-300 hover:bg-slate-700/50 transition"
                      title={t.speakAloud}
                    >
                      <Volume2 className="w-3.5 h-3.5" />
                    </button>
                  </div>
                )}
              </div>
              {msg.role === "user" && (
                <div className="w-7 h-7 rounded-xl bg-slate-700/80 text-slate-200 flex items-center justify-center shrink-0 mt-0.5">
                  <User className="w-4 h-4" />
                </div>
              )}
            </div>
          ))}

          {activeTools.map((act) => (
            <ActionCard
              key={act.id}
              activity={act}
              lang={lang}
              developerMode={developerMode}
            />
          ))}

          {isBusy && !isStreaming && activeTools.every((a) => a.status !== "pending") && (
            <div className="h-0.5 rounded-full aegis-shimmer" aria-hidden="true" />
          )}
        </div>

        {/* Confirmation for dangerous actions */}
        {pendingConfirmation && (
          <div className="aegis-rise mx-4 mb-2 p-3.5 rounded-2xl bg-amber-500/10 border border-amber-500/40 backdrop-blur-md">
            <div className="flex items-start gap-2.5">
              <ShieldAlert className="w-5 h-5 text-amber-400 shrink-0 mt-0.5" />
              <div className="flex-1 min-w-0">
                <div className="font-semibold text-sm text-amber-200">{t.confirmTitle}</div>
                <p className="text-[13px] text-amber-100/90 leading-relaxed mt-0.5">
                  {(lang === "ar" ? pendingConfirmation.messageAr : pendingConfirmation.messageEn) ||
                    pendingConfirmation.messageAr ||
                    pendingConfirmation.messageEn ||
                    t.confirmDefault}
                </p>
                {developerMode && pendingConfirmation.toolName && (
                  <div dir="ltr" className="text-[11px] font-mono text-amber-300/70 mt-1 text-start break-all">
                    {pendingConfirmation.toolName}
                    {Object.keys(pendingConfirmation.arguments || {}).length > 0 &&
                      ` · ${Object.values(pendingConfirmation.arguments)
                        .map((v) => (typeof v === "string" ? v : JSON.stringify(v)))
                        .join(" · ")}`}
                  </div>
                )}
              </div>
            </div>
            <div className="flex gap-2 mt-3">
              <button
                onClick={confirmPending}
                className="flex-1 py-2 rounded-xl bg-amber-500 hover:bg-amber-400 text-slate-950 font-semibold text-sm transition"
              >
                {t.confirm}
              </button>
              <button
                onClick={dismissConfirmation}
                className="flex-1 py-2 rounded-xl bg-slate-800 hover:bg-slate-700 text-slate-200 font-medium text-sm transition"
              >
                {t.confirmCancel}
              </button>
            </div>
          </div>
        )}

        {/* Input area */}
        <div className="px-5 pb-4 pt-1 shrink-0">
          {sttDownload && (
            <div className="mb-2">
              <SttDownloadProgress lang={lang} stt={sttDownload} />
            </div>
          )}
          {activeReminders.length > 0 && (
            <div className="mb-2 px-3 py-1.5 rounded-2xl bg-amber-950/50 border border-amber-500/35 flex items-center justify-between gap-2 text-xs text-amber-200">
              <span className="flex items-center gap-2 min-w-0">
                <Clock className="w-3.5 h-3.5 text-amber-400 shrink-0" />
                <span className="truncate">{activeReminders[0].title}</span>
                <span dir="ltr" className="font-mono font-bold text-amber-300 bg-amber-900/60 px-1.5 py-0.5 rounded-md shrink-0">
                  {formatCountdown(activeReminders[0].remaining_seconds || 0)}
                </span>
              </span>
              <button
                onClick={() => {
                  cancelReminder(activeReminders[0].id).catch(() => {});
                  setActiveReminders((prev) => prev.filter((r) => r.id !== activeReminders[0].id));
                }}
                className="p-1 rounded-md text-slate-400 hover:text-rose-400 transition shrink-0"
                title={t.confirmCancel}
              >
                <X className="w-3.5 h-3.5" />
              </button>
            </div>
          )}

          {activeDocument && (
            <div className="mb-2 px-3 py-1.5 rounded-2xl bg-sky-950/60 border border-sky-500/35 flex items-center justify-between gap-2 text-xs text-sky-200">
              <span className="flex items-center gap-2 min-w-0">
                <FileText className="w-3.5 h-3.5 text-sky-400 shrink-0" />
                <span dir="auto" className="truncate font-medium">{activeDocument.filename}</span>
                <span className="text-[10px] text-sky-400/80 bg-sky-900/50 px-1.5 py-0.5 rounded-md shrink-0">
                  {activeDocument.chunk_count} {t.chunks}
                </span>
              </span>
              <span className="flex items-center gap-1 shrink-0">
                <button
                  onClick={() => quickSend(lang === "ar" ? "لخص المستند المرفق" : "Summarize the attached document")}
                  className="px-2 py-0.5 rounded-md bg-sky-500/20 hover:bg-sky-500/30 text-sky-200 transition text-[11px]"
                >
                  {t.summarizeDoc}
                </button>
                <button
                  onClick={() => setActiveDocument(null)}
                  className="p-1 rounded-md text-slate-400 hover:text-rose-400 transition"
                  title={t.confirmCancel}
                >
                  <X className="w-3.5 h-3.5" />
                </button>
              </span>
            </div>
          )}

          {notice && (
            <div
              className={`aegis-rise mb-2 px-3.5 py-2 rounded-2xl border text-[13px] leading-relaxed flex items-start justify-between gap-2 ${
                notice.tone === "warn"
                  ? "bg-amber-950/70 border-amber-500/40 text-amber-100"
                  : "bg-sky-950/70 border-sky-500/35 text-sky-100"
              }`}
              role="status"
            >
              <span>{notice.text}</span>
              <button
                onClick={() => setNotice(null)}
                className="p-0.5 rounded-md opacity-70 hover:opacity-100 transition shrink-0"
                title={t.dismiss}
              >
                <X className="w-3.5 h-3.5" />
              </button>
            </div>
          )}

          {pendingTranscript && (
            <div className="aegis-rise mb-2 px-3.5 py-2 rounded-2xl border bg-emerald-950/60 border-emerald-500/35 text-emerald-100 text-[13px] flex items-center gap-2.5">
              <Check className="w-4 h-4 text-emerald-400 shrink-0" />
              <span className="min-w-0 flex-1">
                <span className="font-medium">{t.youSaid}: </span>
                <span dir="auto" className="break-words">{pendingTranscript}</span>
                <span className="block text-[11px] text-emerald-200/70 mt-0.5">
                  {t.transcriptSending} {t.transcriptEditHint}
                </span>
              </span>
              <span className="flex items-center gap-1 shrink-0">
                <button
                  onClick={() => {
                    cancelPendingTranscript();
                    textInputRef.current?.focus();
                    textInputRef.current?.select();
                  }}
                  className="px-2.5 py-1 rounded-lg bg-emerald-500/20 hover:bg-emerald-500/30 border border-emerald-500/40 text-emerald-100 text-[11px] font-semibold transition"
                >
                  {lang === "ar" ? "تعديل" : "Edit"}
                </button>
                <button
                  onClick={() => {
                    cancelPendingTranscript();
                    setInput("");
                  }}
                  className="px-2.5 py-1 rounded-lg bg-slate-800/80 hover:bg-rose-500/25 border border-slate-700 text-slate-200 text-[11px] font-semibold transition"
                >
                  {t.confirmCancel}
                </button>
              </span>
            </div>
          )}

          {(isRecording || isTranscribing || speakingNow) && (
            <div
              className={`mb-2 px-3.5 py-2.5 rounded-2xl border flex items-center gap-3 text-[13px] ${
                isTranscribing
                  ? "bg-amber-950/60 border-amber-500/35 text-amber-200"
                  : speakingNow && !isRecording
                    ? "bg-violet-950/60 border-violet-500/35 text-violet-200"
                    : "bg-rose-950/60 border-rose-500/35 text-rose-200"
              }`}
              role="status"
              aria-live="polite"
            >
              {isTranscribing ? (
                <Loader2 className="w-4 h-4 animate-spin shrink-0" />
              ) : speakingNow && !isRecording ? (
                <span className="w-2.5 h-2.5 rounded-full bg-violet-400 aegis-dot-pulse text-violet-400/40 shrink-0" />
              ) : (
                <span className="relative flex w-3 h-3 shrink-0">
                  <span className="absolute inline-flex h-full w-full rounded-full bg-rose-400 opacity-60 animate-ping" />
                  <span className="relative inline-flex rounded-full h-3 w-3 bg-rose-400" />
                </span>
              )}
              <span className="shrink-0 font-medium">
                {isTranscribing
                  ? t.transcribing
                  : speakingNow && !isRecording
                    ? t.speaking
                    : isSpeaking
                      ? t.listening
                      : pttActiveRef.current
                        ? t.releaseToSend
                        : t.listening}
              </span>
              {isRecording && (
                <AudioWaveform isActive level={audioLevel} tone="rose" />
              )}
              {speakingNow && !isRecording && !isTranscribing && (
                <AudioWaveform isActive tone="violet" />
              )}
              {isRecording && (
                <div className="flex-1 h-1.5 bg-slate-950/70 rounded-full overflow-hidden">
                  <div
                    className="h-full bg-gradient-to-l from-emerald-400 via-sky-400 to-rose-400 transition-all duration-75"
                    style={{ width: `${Math.min(100, Math.max(5, audioLevel * 320))}%` }}
                  />
                </div>
              )}
            </div>
          )}

          {/* Quick actions */}
          {!isBusy && !isRecording && (
            <div className="flex gap-1.5 mb-2 overflow-x-auto pb-0.5 aegis-no-scrollbar" aria-label={t.quickActions}>
              {quickActions.map((act) => (
                <button
                  key={act.id}
                  onClick={() => quickSend(act.command)}
                  className="flex items-center gap-1.5 px-3 py-1.5 rounded-full bg-slate-800/60 hover:bg-slate-700/70 border border-slate-700/50 text-xs text-slate-200 transition whitespace-nowrap shrink-0"
                >
                  {act.icon}
                  {act.label}
                </button>
              ))}
            </div>
          )}

          <div
            className={`flex items-end gap-1.5 p-1.5 rounded-[22px] bg-slate-900/70 border backdrop-blur-md transition-all ${
              isRecording
                ? "border-rose-500/60 ring-2 ring-rose-500/20"
                : "border-slate-700/70 focus-within:border-sky-500/60 focus-within:ring-2 focus-within:ring-sky-500/20"
            }`}
          >
            <input
              ref={fileInputRef}
              type="file"
              className="hidden"
              accept=".pdf,.docx,.txt,.md,.py,.json,.csv,.log,.rs,.ts,.js,.html"
              onChange={(e) => {
                if (e.target.files?.[0]) handleFileUpload(e.target.files[0]);
                e.target.value = "";
              }}
            />
            <button
              type="button"
              onClick={() => fileInputRef.current?.click()}
              disabled={isUploadingDoc || isBusy}
              className="p-2.5 rounded-2xl text-slate-400 hover:text-sky-300 hover:bg-sky-500/15 disabled:opacity-40 transition shrink-0"
              title={t.attach}
            >
              {isUploadingDoc ? (
                <Loader2 className="w-[18px] h-[18px] animate-spin text-sky-400" />
              ) : (
                <Paperclip className="w-[18px] h-[18px]" />
              )}
            </button>

            <textarea
              ref={textInputRef}
              value={input}
              onChange={(e) => {
                // Editing the transcribed text cancels its auto-send.
                if (pendingTranscript && e.target.value !== pendingTranscript) {
                  cancelPendingTranscript();
                }
                setInput(e.target.value);
                e.target.style.height = "auto";
                e.target.style.height = `${Math.min(e.target.scrollHeight, 110)}px`;
              }}
              onKeyDown={(e) => {
                if (e.key === "Enter" && !e.shiftKey) {
                  e.preventDefault();
                  handleSend();
                }
              }}
              rows={1}
              autoFocus
              disabled={isTranscribing}
              placeholder={isRecording ? t.placeholderListening : t.placeholder}
              className="flex-1 bg-transparent px-2 py-2.5 text-sm leading-relaxed text-slate-50 placeholder:text-slate-500 focus:outline-none disabled:opacity-60 resize-none max-h-[110px] select-text"
            />

            {/* Push-to-talk */}
            <button
              type="button"
              disabled={isTranscribing || isBusy}
              onPointerDown={(e) => {
                e.preventDefault();
                (e.target as HTMLElement).setPointerCapture?.(e.pointerId);
                startPushToTalk();
              }}
              onPointerUp={stopPushToTalk}
              onPointerCancel={stopPushToTalk}
              onContextMenu={(e) => e.preventDefault()}
              style={{
                transform: isRecording ? `scale(${1 + Math.min(audioLevel, 0.6) * 0.22})` : undefined,
              }}
              className={`p-2.5 rounded-2xl transition-all shrink-0 touch-none ${
                isTranscribing
                  ? "bg-amber-500/80 text-slate-950 cursor-wait"
                  : isRecording
                    ? "bg-rose-500 text-white shadow-lg shadow-rose-500/40 aegis-listening-ring"
                    : sttUnavailable
                      ? "bg-slate-800/70 text-slate-500 hover:text-amber-300"
                      : "bg-slate-800/70 text-slate-300 hover:text-white hover:bg-slate-700"
              } disabled:opacity-50`}
              title={
                sttUnavailable
                  ? sttDownload
                    ? t.sttDownloading
                    : `${t.voiceUnavailable}${
                        developerMode && voiceService?.stt.reason
                          ? `: ${voiceService.stt.reason}`
                          : ""
                      }`
                  : t.pushToTalk
              }
              aria-label={t.pushToTalk}
            >
              {isTranscribing ? (
                <Loader2 className="w-[18px] h-[18px] animate-spin" />
              ) : (
                <Mic className="w-[18px] h-[18px]" />
              )}
            </button>

            {/* Send / instant cancel */}
            {isBusy ? (
              <button
                type="button"
                onClick={cancel}
                className="flex items-center gap-1.5 px-3.5 py-2.5 rounded-2xl bg-rose-500 hover:bg-rose-400 text-white font-semibold text-[13px] transition shadow-md shadow-rose-500/30 shrink-0"
                title={`${t.cancel} (Esc)`}
              >
                <Square className="w-3.5 h-3.5 fill-current" />
                {t.cancel}
              </button>
            ) : (
              <button
                type="button"
                onClick={handleSend}
                disabled={!input.trim() || isTranscribing}
                className="p-2.5 rounded-2xl bg-sky-500 hover:bg-sky-400 disabled:opacity-35 disabled:cursor-not-allowed text-slate-950 transition shadow-md shadow-sky-500/25 shrink-0"
                title={t.send}
                aria-label={t.send}
              >
                <Send className="w-[18px] h-[18px] rtl:-scale-x-100" />
              </button>
            )}
          </div>
        </div>

        {/* Resize handles: frameless/transparent windows get no OS border,
            so edges and corners are explicit drag zones. */}
        {!isMaximized && (
          <>
            <div onMouseDown={startWindowResize("North")} className="absolute top-0 inset-x-3 h-[6px] cursor-ns-resize z-[60]" aria-hidden="true" />
            <div onMouseDown={startWindowResize("South")} className="absolute bottom-0 inset-x-3 h-[6px] cursor-ns-resize z-[60]" aria-hidden="true" />
            <div onMouseDown={startWindowResize("West")} className="absolute left-0 inset-y-3 w-[6px] cursor-ew-resize z-[60]" aria-hidden="true" />
            <div onMouseDown={startWindowResize("East")} className="absolute right-0 inset-y-3 w-[6px] cursor-ew-resize z-[60]" aria-hidden="true" />
            <div onMouseDown={startWindowResize("NorthWest")} className="absolute top-0 left-0 w-3.5 h-3.5 cursor-nwse-resize z-[61]" aria-hidden="true" />
            <div onMouseDown={startWindowResize("NorthEast")} className="absolute top-0 right-0 w-3.5 h-3.5 cursor-nesw-resize z-[61]" aria-hidden="true" />
            <div onMouseDown={startWindowResize("SouthWest")} className="absolute bottom-0 left-0 w-3.5 h-3.5 cursor-nesw-resize z-[61]" aria-hidden="true" />
            <div onMouseDown={startWindowResize("SouthEast")} className="absolute bottom-0 right-0 w-3.5 h-3.5 cursor-nwse-resize z-[61]" aria-hidden="true" />
          </>
        )}

        {/* Panels */}
        {showOnboarding && <OnboardingCard lang={lang} onClose={closeOnboarding} />}
        {showHistory && (
          <HistoryPanel
            lang={lang}
            sessions={sessions}
            currentSessionId={sessionId}
            onOpen={openSession}
            onDelete={handleDeleteSession}
            onNew={startNewChat}
            onClose={() => setShowHistory(false)}
          />
        )}
        {showMemory && <MemoryPanel lang={lang} onClose={() => setShowMemory(false)} />}
        {showTelemetry && (
          <SystemTelemetryModal
            telemetry={telemetry}
            runtimeStatus={runtimeStatus}
            onClose={() => setShowTelemetry(false)}
          />
        )}
        <SettingsModal
          isOpen={isSettingsOpen}
          onClose={() => setIsSettingsOpen(false)}
          lang={lang}
          settings={userSettings}
          onSettingsUpdated={(settings) => {
            setUserSettings(settings);
            if (settings.language === "ar" || settings.language === "en") {
              setLang(settings.language);
            }
          }}
          sessionId={sessionId}
          onClearChat={clearCurrentChat}
          developerMode={developerMode}
          onDeveloperModeChange={handleDeveloperModeChange}
          runtimeStatus={runtimeStatus}
          onRefreshRuntime={refreshTelemetry}
          coreConnected={isConnected}
        />
      </div>
    </div>
  );
};

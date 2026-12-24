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
} from "lucide-react";
import { AudioWaveform } from "./AudioWaveform";
import { ActionCard } from "./ActionCard";
import { MessageContent } from "./MessageContent";
import { ModelSetupBanner } from "./ModelSetupBanner";
import { SystemTelemetryModal } from "./SystemTelemetryModal";
import { SettingsModal } from "./SettingsModal";
import { OnboardingCard } from "./OnboardingCard";
import { MemoryPanel } from "./MemoryPanel";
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
  SystemTelemetry,
  AIRuntimeStatus,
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

export const CompanionOverlay: React.FC = () => {
  const [sessionId] = useState(
    () => "session-" + Math.random().toString(36).substring(7)
  );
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

  const refreshVoiceService = useCallback(() => {
    fetchVoiceServiceStatus()
      .then(setVoiceService)
      .catch(() => setVoiceService(null)); // unknown, not "unavailable"
  }, []);

  const handleTranscription = useCallback(
    (text: string) => {
      const trimmed = text.trim();
      if (!trimmed) return;
      const s = STRINGS[langRef.current];
      showNotice(`${s.youSaid}: ${trimmed}`, "info", 4000);
      setInput("");
      if (!sendMessageRef.current(trimmed)) showNotice(s.coreOfflineQueued, "warn", 7000);
    },
    [showNotice]
  );

  const handleVoiceNoticeKind = useCallback(
    (kind: VoiceNoticeKind, message: string) => {
      const s = STRINGS[langRef.current];
      if (kind === "empty") showNotice(s.emptyTranscription, "warn");
      else if (kind === "too_short") showNotice(s.tooShort, "warn");
      else if (kind === "mic_denied") showNotice(s.micDenied, "warn", 6000);
      else showNotice(`${s.voiceUnavailable}: ${message}`, "warn", 7000);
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

  const handleStreamFinished = useCallback(
    (fullText: string) => {
      if (userSettings?.auto_speak && fullText.trim()) {
        triggerVoiceSpeech(fullText.trim()).catch(() => {});
      }
    },
    [userSettings]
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
  const [coreVersion, setCoreVersion] = useState("");
  const [isDragging, setIsDragging] = useState(false);
  const [activeDocument, setActiveDocument] = useState<DocumentItem | null>(null);
  const [isUploadingDoc, setIsUploadingDoc] = useState(false);
  const fileInputRef = useRef<HTMLInputElement>(null);
  const textInputRef = useRef<HTMLTextAreaElement>(null);
  const scrollRef = useRef<HTMLDivElement>(null);
  const nearBottomRef = useRef(true);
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
          if (typeof h.version === "string") setCoreVersion(h.version);
        })
        .catch(() => {});
    }
  }, [isConnected, refreshVoiceService]);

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
  const tauriInvoke = (cmd: string, args?: Record<string, unknown>) => {
    const tauri = (window as unknown as {
      __TAURI__?: { core?: { invoke?: (c: string, a?: Record<string, unknown>) => Promise<unknown> } };
    }).__TAURI__;
    return tauri?.core?.invoke ? tauri.core.invoke(cmd, args) : null;
  };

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
    let query = trimmed;
    if (activeDocument && !/(?:مستند|ملف|document|file)/i.test(query)) {
      query = langRef.current === "ar" ? `ابحث في المستند عن: ${query}` : `Search the document for: ${query}`;
    }
    sendAndReport(query);
    setInput("");
    if (textInputRef.current) textInputRef.current.style.height = "auto";
    nearBottomRef.current = true;
  }, [input, isBusy, pendingConfirmation, activeDocument, sendAndReport]);

  const quickSend = useCallback(
    (command: string) => {
      if (isBusy) return;
      nearBottomRef.current = true;
      sendAndReport(command);
    },
    [isBusy, sendAndReport]
  );

  const handleSpeak = async (text: string) => {
    const ok = await triggerVoiceSpeech(text).catch(() => false);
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
      setWakeWordStatus(await toggleWakeWord());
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
      const reason = voiceService.stt.reason ? `: ${voiceService.stt.reason}` : "";
      showNotice(`${t.voiceUnavailable}${reason}`, "warn", 7000);
      refreshVoiceService();
      return;
    }
    pttActiveRef.current = true;
    startRecording({ pushToTalk: true });
  }, [isRecording, isTranscribing, isBusy, voiceService, showNotice, t, refreshVoiceService, startRecording]);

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
        setInput("");
        textInputRef.current?.focus();
        return;
      }
      if (e.key === "Escape") {
        e.preventDefault();
        if (menuOpen) setMenuOpen(false);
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

  // --- derived display state -------------------------------------------------------
  const visualState: AgentState = isRecording
    ? "listening"
    : isTranscribing
      ? "thinking"
      : agentStatus.state;
  const coreLabel = lang === "ar" ? agentStatus.labelAr : agentStatus.labelEn;
  const statusLabel = isTranscribing
    ? t.transcribing
    : isRecording
      ? t.listening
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

  const quickActions = [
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
        className={`aegis-glass relative w-full h-full flex flex-col rounded-[26px] overflow-hidden select-none ${
          userSettings?.theme === "oled"
            ? "theme-oled"
            : userSettings?.theme === "light"
              ? "theme-light"
              : ""
        }`}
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

        {/* Header */}
        <header className="pywebview-drag-region flex items-center gap-2 px-4 pt-3 pb-2.5 shrink-0 cursor-move">
          <div className="relative shrink-0">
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
          <div className="min-w-0 leading-tight">
            <div className="flex items-center gap-1.5">
              <h1 className="font-bold text-sm text-slate-50 whitespace-nowrap">{t.appName}</h1>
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
                      ? "emerald"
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
                          ? wakeWordStatus.active_model.replace(/_/g, " ")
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
                        clearMessages();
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
          className="flex-1 overflow-y-auto px-4 py-3 space-y-3"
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
                className={`max-w-[86%] px-4 py-3 shadow-sm ${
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
                    <MessageContent content={msg.content} />
                    {msg.streaming && <span className="aegis-caret" aria-hidden="true" />}
                  </div>
                )}

                {msg.cancelled && (
                  <div className="mt-1.5 text-[11px] text-slate-400">{t.cancelled}</div>
                )}

                {msg.role === "assistant" && !msg.streaming && msg.content && (
                  <div className="mt-2 pt-2 border-t border-slate-700/40 flex items-center gap-2 text-[11px] text-slate-500">
                    {msg.latencyMs !== undefined && (
                      <span title={t.latency} className="flex items-center gap-1">
                        <Clock className="w-3 h-3" />
                        {formatLatency(msg.latencyMs)}
                        {msg.firstTokenMs !== undefined &&
                          ` · ${t.firstToken} ${formatLatency(msg.firstTokenMs)}`}
                      </span>
                    )}
                    {(msg.provider || msg.model) && (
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
            <ActionCard key={act.id} activity={act} lang={lang} />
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
                {pendingConfirmation.toolName && (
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
        <div className="px-4 pb-4 pt-1 shrink-0">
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

          {(isRecording || isTranscribing) && (
            <div
              className={`mb-2 px-3.5 py-2 rounded-2xl border flex items-center gap-3 text-[13px] ${
                isTranscribing
                  ? "bg-amber-950/60 border-amber-500/35 text-amber-200"
                  : "bg-rose-950/60 border-rose-500/35 text-rose-200"
              }`}
            >
              {isTranscribing ? (
                <Loader2 className="w-4 h-4 animate-spin shrink-0" />
              ) : (
                <span className="w-2 h-2 rounded-full bg-rose-400 aegis-dot-pulse text-rose-400/40 shrink-0" />
              )}
              <span className="shrink-0">
                {isTranscribing
                  ? t.transcribing
                  : isSpeaking
                    ? t.listening
                    : pttActiveRef.current
                      ? t.releaseToSend
                      : t.listening}
              </span>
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
                    ? "bg-rose-500 text-white shadow-lg shadow-rose-500/40"
                    : sttUnavailable
                      ? "bg-slate-800/70 text-slate-500 hover:text-amber-300"
                      : "bg-slate-800/70 text-slate-300 hover:text-white hover:bg-slate-700"
              } disabled:opacity-50`}
              title={
                sttUnavailable
                  ? `${t.voiceUnavailable}${voiceService?.stt.reason ? `: ${voiceService.stt.reason}` : ""}`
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

        {/* Panels */}
        {showOnboarding && <OnboardingCard lang={lang} onClose={closeOnboarding} />}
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
          settings={userSettings ? { ...userSettings, language: lang } : userSettings}
          onSettingsUpdated={(settings) => {
            setUserSettings(settings);
            if (settings.language === "ar" || settings.language === "en") {
              setLang(settings.language);
            }
          }}
          sessionId={sessionId}
          onClearChat={clearMessages}
        />
      </div>
    </div>
  );
};

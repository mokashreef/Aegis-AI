import React, { useState, useEffect } from "react";
import {
  X,
  Settings as SettingsIcon,
  Palette,
  Volume2,
  Sliders,
  Database,
  Play,
  Square,
  Check,
  Globe,
  Plus,
  Trash2,
  RotateCcw,
  Keyboard,
  Package,
  FolderOpen,
  CheckCircle,
  Loader2,
  Moon,
  Circle,
  Sun,
  Monitor,
  Wrench,
  Cpu,
  Download,
  Mic,
  Radio,
} from "lucide-react";
import {
  AIRuntimeStatus,
  OnboardingStatus,
  PullProgress,
  UserSettings,
  VoiceCatalogItem,
  QuickActionItem,
  InstallerStatus,
  VoiceServiceStatus,
  WakeWordStatus,
} from "../types";
import {
  fetchVoiceCatalog,
  playVoicePreview,
  updateSettings,
  clearSessionHistory,
  fetchInstallerStatus,
  buildOneClickInstaller,
  openInstallerFolder,
  launchInstaller,
  fetchVoiceServiceStatus,
  fetchOnboardingStatus,
  pullModelStream,
  fetchWakeWordStatus,
  toggleWakeWord,
  configureWakeWord,
} from "../services/api";
import { Lang, STRINGS } from "../i18n";
import { ShortcutsCard } from "./ShortcutsCard";

const DEFAULT_FALLBACK_SETTINGS: UserSettings = {
  theme: "dark",
  language: "auto",
  auto_speak: false,
  tts_voice: "ar-SA-HamedNeural",
  tts_rate: "0%",
  default_browser: "chrome",
  global_hotkey: "Alt+Space",
  start_with_windows: true,
  stt_model: "base",
  quick_actions: [],
};

interface SettingsModalProps {
  isOpen: boolean;
  onClose: () => void;
  lang: Lang;
  settings: UserSettings | null;
  onSettingsUpdated: (newSettings: UserSettings) => void;
  sessionId: string;
  onClearChat: () => void;
  developerMode: boolean;
  onDeveloperModeChange: (on: boolean) => void;
  runtimeStatus: AIRuntimeStatus | null;
  onRefreshRuntime: () => void;
  coreConnected: boolean;
}

type TabType = "general" | "voice" | "actions" | "system";

export const SettingsModal: React.FC<SettingsModalProps> = ({
  isOpen,
  onClose,
  lang,
  settings,
  onSettingsUpdated,
  sessionId,
  onClearChat,
  developerMode,
  onDeveloperModeChange,
  runtimeStatus,
  onRefreshRuntime,
  coreConnected,
}) => {
  const t = STRINGS[lang];
  const [activeTab, setActiveTab] = useState<TabType>("general");
  const [voices, setVoices] = useState<VoiceCatalogItem[]>([]);
  const [localSettings, setLocalSettings] = useState<UserSettings>(settings || DEFAULT_FALLBACK_SETTINGS);
  const [isPlayingPreview, setIsPlayingPreview] = useState<string | null>(null);
  const [isSaving, setIsSaving] = useState(false);
  const [newActionTitle, setNewActionTitle] = useState("");
  const [newActionCommand, setNewActionCommand] = useState("");
  const [showAddAction, setShowAddAction] = useState(false);
  const [clearSuccess, setClearSuccess] = useState(false);
  const [isRecordingHotkey, setIsRecordingHotkey] = useState(false);
  const [hotkeySavedNotice, setHotkeySavedNotice] = useState(false);

  // Provider / voice-model state, straight from the core
  const [voiceService, setVoiceService] = useState<VoiceServiceStatus | null>(null);
  const [onboarding, setOnboarding] = useState<OnboardingStatus | null>(null);
  const [pullProgress, setPullProgress] = useState<PullProgress | null>(null);
  const [isPullingModel, setIsPullingModel] = useState(false);
  const [pullError, setPullError] = useState<string | null>(null);
  const [sttNotice, setSttNotice] = useState<string | null>(null);
  const [saveError, setSaveError] = useState<string | null>(null);
  const [wakeStatus, setWakeStatus] = useState<WakeWordStatus | null>(null);
  const [wakeBusy, setWakeBusy] = useState(false);
  const [wakeNotice, setWakeNotice] = useState<string | null>(null);
  const [wakeThreshold, setWakeThreshold] = useState<number | null>(null);

  // One-Click Installer state
  const [installerStatus, setInstallerStatus] = useState<InstallerStatus | null>(null);
  const [isBuildingInstaller, setIsBuildingInstaller] = useState(false);
  const [installerError, setInstallerError] = useState<string | null>(null);
  const [installerSuccess, setInstallerSuccess] = useState(false);

  const handleRecordKeyDown = (e: React.KeyboardEvent) => {
    e.preventDefault();
    e.stopPropagation();

    // Ignore standalone modifier presses
    if (["Control", "Alt", "Shift", "Meta"].includes(e.key)) {
      return;
    }

    const modifiers: string[] = [];
    if (e.ctrlKey) modifiers.push("Ctrl");
    if (e.altKey) modifiers.push("Alt");
    if (e.shiftKey) modifiers.push("Shift");
    if (e.metaKey) modifiers.push("Win");

    let keyName = e.key;
    if (keyName === " ") keyName = "Space";
    else if (keyName.length === 1) keyName = keyName.toUpperCase();

    const formatted = modifiers.length > 0 ? `${modifiers.join("+")}+${keyName}` : keyName;
    handleSaveField("global_hotkey", formatted);
    setIsRecordingHotkey(false);
    setHotkeySavedNotice(true);
    setTimeout(() => setHotkeySavedNotice(false), 3000);
  };

  useEffect(() => {
    if (settings) setLocalSettings(settings);
  }, [settings]);

  useEffect(() => {
    if (isOpen) {
      fetchVoiceCatalog()
        .then(setVoices)
        .catch((err) => console.error("Failed fetching voice catalog:", err));
      fetchInstallerStatus()
        .then(setInstallerStatus)
        .catch((err) => console.error("Failed fetching installer status:", err));
      fetchVoiceServiceStatus()
        .then(setVoiceService)
        .catch(() => setVoiceService(null));
      fetchOnboardingStatus()
        .then(setOnboarding)
        .catch(() => setOnboarding(null));
      fetchWakeWordStatus()
        .then((w) => {
          setWakeStatus(w);
          setWakeThreshold(w.confidence_threshold);
        })
        .catch(() => setWakeStatus(null));
      onRefreshRuntime();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [isOpen]);

  const ollama = runtimeStatus?.ollama ?? null;
  const smallestModel =
    ollama?.recommended_models && ollama.recommended_models.length > 0
      ? [...ollama.recommended_models].sort((a, b) => a.size_mb - b.size_mb)[0]
      : { id: "qwen2.5:1.5b", name: "Qwen 2.5 (1.5B)", size_mb: 986, description: "" };
  const smallestInstalled = Boolean(ollama?.models.includes(smallestModel.id));
  const canPullSmallModel = Boolean(
    ollama?.server_running && !smallestInstalled && !isPullingModel
  );

  const handlePullSmallModel = async () => {
    setIsPullingModel(true);
    setPullError(null);
    setPullProgress(null);
    try {
      await pullModelStream(smallestModel.id, (prog) => {
        setPullProgress(prog);
        if (prog.status === "success") {
          setIsPullingModel(false);
          setTimeout(onRefreshRuntime, 1000);
        }
      });
      setIsPullingModel(false);
      onRefreshRuntime();
    } catch (err) {
      setPullError(err instanceof Error ? err.message : String(err));
      setIsPullingModel(false);
    }
  };

  const currentSttModel =
    voiceService?.stt.model || localSettings.stt_model || "base";

  const handleSttModelChange = async (model: string) => {
    const previous = localSettings.stt_model || "base";
    setLocalSettings({ ...localSettings, stt_model: model });
    setSttNotice(null);
    try {
      const saved = await updateSettings({ stt_model: model });
      onSettingsUpdated(saved);
      setSttNotice(
        lang === "ar"
          ? "حُفظ اختيار موديل الصوت. قد يحتاج إعادة تشغيل النواة ليُفعَّل."
          : "Voice model choice saved. It may need a core restart to take effect."
      );
    } catch (err) {
      // The core rejected it — say so and revert instead of pretending.
      setLocalSettings({ ...localSettings, stt_model: previous });
      setSttNotice(
        lang === "ar"
          ? `النواة لم تقبل تغيير موديل الصوت${developerMode && err instanceof Error ? `: ${err.message}` : ""}. بقي الموديل الحالي كما هو.`
          : `The core did not accept the voice model change${developerMode && err instanceof Error ? `: ${err.message}` : ""}. The current model is unchanged.`
      );
    }
  };

  const handleToggleWake = async () => {
    setWakeBusy(true);
    setWakeNotice(null);
    try {
      const status = await toggleWakeWord();
      setWakeStatus(status);
      setWakeThreshold(status.confidence_threshold);
      setWakeNotice(
        status.is_running
          ? lang === "ar"
            ? "كلمة النداء مفعّلة الآن."
            : "Wake word is now on."
          : lang === "ar"
            ? "أُوقفت كلمة النداء."
            : "Wake word is now off."
      );
    } catch (err) {
      setWakeNotice(
        lang === "ar"
          ? `تعذّر تغيير حالة كلمة النداء من النواة${developerMode && err instanceof Error ? `: ${err.message}` : ""}.`
          : `Could not change the wake word state from the core${developerMode && err instanceof Error ? `: ${err.message}` : ""}.`
      );
    } finally {
      setWakeBusy(false);
    }
  };

  const handleWakeThresholdCommit = async (value: number) => {
    const previous = wakeStatus?.confidence_threshold;
    setWakeNotice(null);
    try {
      const status = await configureWakeWord({ confidence_threshold: value });
      setWakeStatus(status);
      setWakeThreshold(status.confidence_threshold);
      setWakeNotice(
        lang === "ar" ? "حُفظت حساسية كلمة النداء." : "Wake word sensitivity saved."
      );
    } catch (err) {
      if (previous !== undefined) setWakeThreshold(previous);
      setWakeNotice(
        lang === "ar"
          ? `لم تُحفظ الحساسية — النواة لم تستجب${developerMode && err instanceof Error ? `: ${err.message}` : ""}.`
          : `Sensitivity was not saved — the core did not respond${developerMode && err instanceof Error ? `: ${err.message}` : ""}.`
      );
    }
  };

  const handleBuildInstaller = async () => {
    setIsBuildingInstaller(true);
    setInstallerError(null);
    setInstallerSuccess(false);
    try {
      const res = await buildOneClickInstaller();
      setInstallerStatus(res);
      setInstallerSuccess(true);
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : "فشل إنشاء ملف التثبيت";
      setInstallerError(msg);
    } finally {
      setIsBuildingInstaller(false);
    }
  };

  if (!isOpen) return null;

  const handleSaveField = async <K extends keyof UserSettings>(
    key: K,
    val: UserSettings[K]
  ) => {
    const previous = localSettings;
    const updated = { ...localSettings, [key]: val };
    setLocalSettings(updated);
    setIsSaving(true);
    setSaveError(null);
    try {
      const saved = await updateSettings({ [key]: val });
      // Trust the core's saved copy, so what is shown is what persists
      // across restarts — and the parent applies it immediately.
      setLocalSettings(saved);
      onSettingsUpdated(saved);
    } catch (err) {
      console.error(`Failed saving setting ${String(key)}:`, err);
      // Never pretend a setting saved when it did not: revert visibly.
      setLocalSettings(previous);
      setSaveError(
        lang === "ar"
          ? `لم يُحفظ هذا الإعداد — النواة لم تستجب أو رفضته${developerMode && err instanceof Error ? `: ${err.message}` : ""}. أُعيدت القيمة السابقة.`
          : `This setting was not saved — the core did not respond or rejected it${developerMode && err instanceof Error ? `: ${err.message}` : ""}. Previous value restored.`
      );
    } finally {
      setIsSaving(false);
    }
  };

  const handleTestVoice = async (voiceId: string) => {
    try {
      setIsPlayingPreview(voiceId);
      await playVoicePreview(voiceId, localSettings.tts_rate);
    } catch (err) {
      console.error("Failed playing preview:", err);
      setSaveError(
        lang === "ar"
          ? "تعذّر تشغيل معاينة الصوت — تحقق من اتصال النواة والإنترنت."
          : "Could not play the voice preview — check the core and your connection."
      );
    } finally {
      setIsPlayingPreview(null);
    }
  };

  const handleToggleAction = async (actionId: string) => {
    const updatedActions = (localSettings.quick_actions || []).map((act) =>
      act.id === actionId ? { ...act, enabled: !act.enabled } : act
    );
    await handleSaveField("quick_actions", updatedActions);
  };

  const handleAddAction = async () => {
    if (!newActionTitle.trim() || !newActionCommand.trim()) return;
    const newAct: QuickActionItem = {
      id: "act_" + Date.now(),
      title: newActionTitle.trim(),
      title_ar: newActionTitle.trim(),
      command: newActionCommand.trim(),
      icon: "app",
      enabled: true,
    };
    const updated = [...(localSettings.quick_actions || []), newAct];
    await handleSaveField("quick_actions", updated);
    setNewActionTitle("");
    setNewActionCommand("");
    setShowAddAction(false);
  };

  const handleDeleteAction = async (actionId: string) => {
    const updated = (localSettings.quick_actions || []).filter((a) => a.id !== actionId);
    await handleSaveField("quick_actions", updated);
  };

  const handleClearHistory = async () => {
    if (!window.confirm("هل أنت متأكد من مسح جميع رسائل الجلسة الحالية؟")) return;
    try {
      await clearSessionHistory(sessionId);
      onClearChat();
      setClearSuccess(true);
      setTimeout(() => setClearSuccess(false), 2500);
    } catch (err) {
      console.error("Failed clearing history:", err);
    }
  };

  const isLight = localSettings.theme === "light";
  const isOled = localSettings.theme === "oled";

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/60 backdrop-blur-sm select-none">
      <div
        className={`w-full max-w-2xl rounded-2xl border shadow-2xl flex flex-col h-[540px] overflow-hidden transition-colors ${
          isLight
            ? "bg-white border-slate-200 text-slate-800"
            : isOled
            ? "bg-black border-neutral-800 text-white"
            : "bg-[#0f172a] border-slate-800 text-slate-100"
        }`}
      >
        {/* Header */}
        <div
          className={`flex items-center justify-between px-5 py-3.5 border-b shrink-0 ${
            isLight ? "bg-slate-50 border-slate-200" : "bg-slate-900 border-slate-800"
          }`}
        >
          <div className="flex items-center gap-2.5">
            <div className="p-1.5 rounded-lg bg-sky-500/15 text-sky-400 border border-sky-500/30">
              <SettingsIcon className="w-4 h-4" />
            </div>
            <div>
              <h2 className="font-bold text-sm tracking-wide">
                {lang === "ar" ? "إعدادات وتخصيص Aegis AI" : "Settings & Customization"}
              </h2>
              <p className="text-[11px] text-slate-400 font-mono">
                {isSaving ? (lang === "ar" ? "جارٍ الحفظ في النواة…" : "Saving to the core…") : (lang === "ar" ? "كل إعداد يُحفظ في النواة ويُطبَّق فوراً" : "Every setting saves to the core and applies immediately")}
              </p>
            </div>
          </div>
          <button
            onClick={onClose}
            className={`p-1.5 rounded-lg transition ${
              isLight ? "hover:bg-slate-200 text-slate-500" : "hover:bg-slate-800 text-slate-400"
            }`}
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        {/* Tab Navigation */}
        <div
          className={`flex items-center gap-1 px-4 py-2 border-b shrink-0 ${
            isLight ? "bg-slate-100/70 border-slate-200" : "bg-slate-950/60 border-slate-800/80"
          }`}
        >
          <button
            onClick={() => setActiveTab("general")}
            className={`flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium transition ${
              activeTab === "general"
                ? "bg-sky-500 text-white shadow-sm"
                : isLight
                ? "text-slate-600 hover:bg-slate-200"
                : "text-slate-400 hover:bg-slate-800"
            }`}
          >
            <Palette className="w-3.5 h-3.5" />
            <span>{lang === "ar" ? "عام والمظهر" : "General & Theme"}</span>
          </button>

          <button
            onClick={() => setActiveTab("voice")}
            className={`flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium transition ${
              activeTab === "voice"
                ? "bg-sky-500 text-white shadow-sm"
                : isLight
                ? "text-slate-600 hover:bg-slate-200"
                : "text-slate-400 hover:bg-slate-800"
            }`}
          >
            <Volume2 className="w-3.5 h-3.5" />
            <span>{lang === "ar" ? "الصوت والتحدث" : "Voice & Speech"}</span>
          </button>

          <button
            onClick={() => setActiveTab("actions")}
            className={`flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium transition ${
              activeTab === "actions"
                ? "bg-sky-500 text-white shadow-sm"
                : isLight
                ? "text-slate-600 hover:bg-slate-200"
                : "text-slate-400 hover:bg-slate-800"
            }`}
          >
            <Sliders className="w-3.5 h-3.5" />
            <span>{lang === "ar" ? "الشاشة الرئيسية" : "Quick Actions"}</span>
          </button>

          <button
            onClick={() => setActiveTab("system")}
            className={`flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium transition ${
              activeTab === "system"
                ? "bg-sky-500 text-white shadow-sm"
                : isLight
                ? "text-slate-600 hover:bg-slate-200"
                : "text-slate-400 hover:bg-slate-800"
            }`}
          >
            <Database className="w-3.5 h-3.5" />
            <span>{lang === "ar" ? "النظام والبيانات" : "System & Data"}</span>
          </button>
        </div>

        {/* Tab Body */}
        <div className="flex-1 overflow-y-auto p-5 space-y-5">
          {!coreConnected && (
            <div className="p-3 rounded-xl bg-amber-500/10 border border-amber-500/35 text-amber-200 text-xs leading-relaxed">
              {lang === "ar"
                ? "النواة غير متصلة الآن (قيد التشغيل غالباً). إعدادات النواة لن تُحفظ حتى تتصل؛ وضع المطوّر وحده يُحفظ على هذا الجهاز فوراً."
                : "The core is not connected right now (probably still starting). Core settings won't save until it connects; developer mode alone saves on this device immediately."}
            </div>
          )}
          {saveError && (
            <div className="p-3 rounded-xl bg-rose-500/10 border border-rose-500/35 text-rose-200 text-xs leading-relaxed" role="alert">
              {saveError}
            </div>
          )}
          {/* TAB 1: GENERAL */}
          {activeTab === "general" && (
            <div className="space-y-4">
              {/* Language Lock */}
              <div
                className={`p-4 rounded-xl border ${
                  isLight ? "bg-slate-50 border-slate-200" : "bg-slate-900/60 border-slate-800"
                }`}
              >
                <div className="flex items-center justify-between mb-2">
                  <div>
                    <h3 className="text-xs font-bold uppercase tracking-wider text-sky-400">
                      {lang === "ar" ? "لغة الرد الإلزامية (Language Lock)" : "Response Language Lock"}
                    </h3>
                    <p className="text-xs text-slate-400 mt-0.5">
                      {lang === "ar"
                        ? "تحديد لغة الإجابة دائماً بغض النظر عن اللغة التي تكتب بها"
                        : "Force Aegis to always formulate replies in this language"}
                    </p>
                  </div>
                  <Globe className="w-4 h-4 text-sky-400" />
                </div>
                <div className="grid grid-cols-3 gap-2 mt-3">
                  {[
                    { id: "auto", label: "تلقائي (Auto)", desc: "حسب لغة المستخدم" },
                    { id: "ar", label: "العربية (دائماً)", desc: "يرد دائماً بالعربية" },
                    { id: "en", label: "English (Always)", desc: "Always in English" },
                  ].map((opt) => (
                    <button
                      key={opt.id}
                      onClick={() => handleSaveField("language", opt.id as "auto" | "ar" | "en")}
                      className={`p-2.5 rounded-xl border text-left transition ${
                        localSettings.language === opt.id
                          ? "bg-sky-500/20 border-sky-500 text-sky-300 font-bold"
                          : isLight
                          ? "bg-white border-slate-200 text-slate-700 hover:bg-slate-100"
                          : "bg-slate-800/80 border-slate-700/60 text-slate-400 hover:text-slate-200"
                      }`}
                    >
                      <div className="text-xs">{opt.label}</div>
                      <div className="text-[10px] text-slate-400 font-mono mt-0.5">{opt.desc}</div>
                    </button>
                  ))}
                </div>
              </div>

              {/* Theme Mode */}
              <div
                className={`p-4 rounded-xl border ${
                  isLight ? "bg-slate-50 border-slate-200" : "bg-slate-900/60 border-slate-800"
                }`}
              >
                <h3 className="text-xs font-bold uppercase tracking-wider text-sky-400 mb-1">
                  {lang === "ar" ? "مظهر الواجهة (Theme Mode)" : "Appearance Theme"}
                </h3>
                <p className="text-xs text-slate-400 mb-3">
                  {lang === "ar"
                    ? "التبديل بين الوضع الداكن المتوازن (Dark Slate)، الأسود الفاحم (OLED)، أو الزجاجي الفاتح (Light Glass)"
                    : "Switch between Dark Slate, OLED Black, Light Glass, or System appearance"}
                </p>
                <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
                  {[
                    { id: "dark", label: "Dark Slate", label_ar: "دارك سليت", icon: Moon },
                    { id: "oled", label: "OLED Black", label_ar: "أسود فاحم", icon: Circle },
                    { id: "light", label: "Light Glass", label_ar: "زجاجي فاتح", icon: Sun },
                    { id: "system", label: "System Sync", label_ar: "مع النظام", icon: Monitor },
                  ].map((t) => (
                    <button
                      key={t.id}
                      onClick={() => handleSaveField("theme", t.id as "dark" | "oled" | "light" | "system")}
                      className={`p-2.5 rounded-xl border flex flex-col items-center justify-center gap-1 text-xs transition ${
                        localSettings.theme === t.id
                          ? "bg-sky-500/20 border-sky-500 text-sky-300 font-bold shadow-sm"
                          : isLight
                          ? "bg-white border-slate-200 text-slate-700 hover:bg-slate-100"
                          : isOled
                          ? "bg-black border-neutral-800 text-neutral-300 hover:text-white"
                          : "bg-slate-800/80 border-slate-700/60 text-slate-400 hover:text-slate-200"
                      }`}
                    >
                      <t.icon className="w-4 h-4" />
                      <span className="font-semibold text-center leading-tight">
                        {lang === "ar" ? t.label_ar : t.label}
                      </span>
                    </button>
                  ))}
                </div>
              </div>

              {/* Model provider / Ollama */}
              <div
                className={`p-4 rounded-xl border ${
                  isLight ? "bg-slate-50 border-slate-200" : "bg-slate-900/60 border-slate-800"
                }`}
              >
                <div className="flex items-center justify-between mb-1">
                  <h3 className="text-xs font-bold uppercase tracking-wider text-sky-400 flex items-center gap-1.5">
                    <Cpu className="w-4 h-4" />
                    {lang === "ar" ? "مزوّد النموذج" : "Model provider"}
                  </h3>
                  <span dir="ltr" className="text-[11px] font-mono text-slate-400">
                    {onboarding?.provider || runtimeStatus?.active_provider || "—"}
                  </span>
                </div>
                <p className="text-xs text-slate-400 leading-relaxed">
                  {lang === "ar"
                    ? "المزوّد الحالي كما تبلغه النواة. النموذج المحلي عبر Ollama يعمل دون إنترنت بعد تنزيله."
                    : "The current provider as reported by the core. A local Ollama model works offline once downloaded."}
                </p>
                <div className="mt-2.5 text-xs text-slate-300 space-y-1">
                  <div className="flex items-center justify-between gap-2">
                    <span>Ollama</span>
                    <span className={ollama?.server_running ? "text-emerald-300" : "text-amber-300"}>
                      {ollama?.server_running
                        ? lang === "ar"
                          ? "يعمل"
                          : "Running"
                        : lang === "ar"
                          ? "غير متاح حالياً"
                          : "Not available right now"}
                    </span>
                  </div>
                  {ollama && ollama.models.length > 0 && (
                    <div className="flex items-center justify-between gap-2">
                      <span>{lang === "ar" ? "الموديلات المنزّلة" : "Downloaded models"}</span>
                      <span dir="ltr" className="font-mono text-[11px] text-slate-400 truncate max-w-[260px]">
                        {ollama.models.join(", ")}
                      </span>
                    </div>
                  )}
                </div>

                {ollama?.server_running && !smallestInstalled && (
                  <button
                    onClick={handlePullSmallModel}
                    disabled={!canPullSmallModel}
                    className="mt-3 w-full flex items-center justify-center gap-2 py-2.5 rounded-xl bg-sky-500 hover:bg-sky-400 disabled:opacity-50 text-slate-950 text-xs font-bold transition"
                  >
                    {isPullingModel ? (
                      <Loader2 className="w-4 h-4 animate-spin" />
                    ) : (
                      <Download className="w-4 h-4" />
                    )}
                    {lang === "ar"
                      ? `تنزيل الموديل المحلي الصغير ${smallestModel.name} (${smallestModel.size_mb} MB تقريباً)`
                      : `Download small local model ${smallestModel.name} (~${smallestModel.size_mb} MB)`}
                  </button>
                )}
                {smallestInstalled && (
                  <p className="mt-2.5 flex items-center gap-1.5 text-xs text-emerald-300">
                    <Check className="w-3.5 h-3.5" />
                    {lang === "ar"
                      ? `الموديل الصغير ${smallestModel.name} منزّل وجاهز.`
                      : `Small model ${smallestModel.name} is downloaded and ready.`}
                  </p>
                )}
                {!ollama?.server_running && (
                  <p className="mt-2.5 text-[11px] leading-relaxed text-slate-500">
                    {lang === "ar"
                      ? "زر التنزيل يظهر فقط عندما يكون Ollama يعمل على الجهاز؛ بدونه يستمر المساعد بالمزوّد الاحتياطي."
                      : "The download button appears only when Ollama is running on this device; without it the assistant keeps using the fallback provider."}
                  </p>
                )}
                {isPullingModel && pullProgress && (
                  <div className="mt-3">
                    <div className="flex items-center justify-between text-[11px] text-slate-300 mb-1">
                      <span dir="ltr" className="font-mono">{pullProgress.model}</span>
                      <span dir="ltr" className="font-mono font-bold text-sky-300">
                        {Math.round(pullProgress.percent)}%
                      </span>
                    </div>
                    <div className="h-2 rounded-full bg-slate-950/70 overflow-hidden">
                      <div
                        className="h-full bg-gradient-to-l from-sky-400 to-emerald-400 transition-all duration-300"
                        style={{ width: `${Math.max(2, pullProgress.percent)}%` }}
                      />
                    </div>
                  </div>
                )}
                {pullError && (
                  <p className="mt-2.5 text-xs text-rose-300 leading-relaxed">
                    {lang === "ar" ? "فشل تنزيل الموديل" : "Model download failed"}
                    {developerMode ? `: ${pullError}` : lang === "ar" ? ". تحقق من الإنترنت وجرّب مجدداً." : ". Check your connection and try again."}
                  </p>
                )}
              </div>

              {/* Default Browser */}
              <div
                className={`p-4 rounded-xl border ${
                  isLight ? "bg-slate-50 border-slate-200" : "bg-slate-900/60 border-slate-800"
                }`}
              >
                <h3 className="text-xs font-bold uppercase tracking-wider text-sky-400 mb-1">
                  {lang === "ar" ? "المتصفح الافتراضي للمواقع" : "Preferred Web Browser"}
                </h3>
                <p className="text-xs text-slate-400 mb-3">
                  {lang === "ar"
                    ? "المتصفح الذي سيُفتح تلقائياً عند طلب فتح المواقع بدون تحديد اسم المتصفح"
                    : "Browser to launch when opening links or websites without specifying a browser"}
                </p>
                <select
                  value={localSettings.default_browser}
                  onChange={(e) =>
                    handleSaveField(
                      "default_browser",
                      e.target.value as "chrome" | "comet" | "msedge" | "brave" | "firefox" | "default"
                    )
                  }
                  className={`w-full p-2.5 rounded-xl text-xs border outline-none font-medium ${
                    isLight
                      ? "bg-white border-slate-300 text-slate-800"
                      : "bg-slate-800 border-slate-700 text-slate-200"
                  }`}
                >
                  <option value="chrome">Google Chrome (جوجل كروم)</option>
                  <option value="comet">Comet (متصفح كومت)</option>
                  <option value="msedge">Microsoft Edge (مايكروسوفت إيدج)</option>
                  <option value="brave">Brave Browser (بريف)</option>
                  <option value="firefox">Mozilla Firefox (فايرفوكس)</option>
                  <option value="default">Default System Browser (متصفح النظام الافتراضي)</option>
                </select>
              </div>

              {/* Developer mode (local to this device) */}
              <div
                className={`p-4 rounded-xl border flex items-center justify-between gap-3 ${
                  isLight ? "bg-slate-50 border-slate-200" : "bg-slate-900/60 border-slate-800"
                }`}
              >
                <div>
                  <h3 className="text-xs font-bold text-slate-200 flex items-center gap-2">
                    <Wrench className="w-4 h-4 text-sky-400" />
                    {t.developerMode}
                  </h3>
                  <p className="text-xs text-slate-400 mt-0.5 leading-relaxed">
                    {t.developerModeHint}
                  </p>
                </div>
                <button
                  type="button"
                  role="switch"
                  aria-checked={developerMode}
                  onClick={() => onDeveloperModeChange(!developerMode)}
                  className={`relative w-11 h-6 rounded-full transition shrink-0 ${
                    developerMode ? "bg-sky-500" : "bg-slate-700"
                  }`}
                >
                  <span
                    className={`absolute top-0.5 w-5 h-5 rounded-full bg-white shadow transition-all ${
                      developerMode ? "start-[22px]" : "start-0.5"
                    }`}
                  />
                </button>
              </div>

              <ShortcutsCard lang={lang} summonHotkey={localSettings.global_hotkey} />

              {/* Start with Windows */}
              <div
                className={`p-4 rounded-xl border flex items-center justify-between ${
                  isLight ? "bg-slate-50 border-slate-200" : "bg-slate-900/60 border-slate-800"
                }`}
              >
                <div>
                  <h3 className="text-xs font-bold text-slate-200">
                    {lang === "ar" ? "البدء التلقائي مع ويندوز" : "Launch on Windows Startup"}
                  </h3>
                  <p className="text-xs text-slate-400 mt-0.5">
                    {lang === "ar"
                      ? "يُحفظ هذا الاختيار في النواة ويُطبَّق عند إعادة تشغيل التطبيق"
                      : "Saved in the core and applied when the app restarts"}
                  </p>
                </div>
                <input
                  type="checkbox"
                  checked={localSettings.start_with_windows}
                  onChange={(e) => handleSaveField("start_with_windows", e.target.checked)}
                  className="w-4 h-4 rounded text-sky-500 cursor-pointer"
                />
              </div>
            </div>
          )}

          {/* TAB 2: VOICE & SPEECH */}
          {activeTab === "voice" && (
            <div className="space-y-4">
              {/* Speech recognition model */}
              <div
                className={`p-4 rounded-xl border ${
                  isLight ? "bg-slate-50 border-slate-200" : "bg-slate-900/60 border-slate-800"
                }`}
              >
                <h3 className="text-xs font-bold text-slate-200 flex items-center gap-2">
                  <Mic className="w-4 h-4 text-sky-400" />
                  {lang === "ar" ? "موديل التعرّف على الصوت" : "Speech recognition model"}
                </h3>
                <p className="text-xs text-slate-400 mt-1 leading-relaxed">
                  {lang === "ar"
                    ? `الحالة من النواة: ${voiceService ? (voiceService.stt.available ? "متاح" : "غير متاح حالياً") : "غير معروفة بعد"}${voiceService?.stt.model ? ` · الموديل الحالي: ${voiceService.stt.model}` : ""}. موديل base أدق للعربية، وtiny أسرع وأخف لكنه أقل دقة.`
                    : `Core status: ${voiceService ? (voiceService.stt.available ? "available" : "not available right now") : "unknown yet"}${voiceService?.stt.model ? ` · current model: ${voiceService.stt.model}` : ""}. base is more accurate for Arabic; tiny is faster and lighter but less accurate.`}
                </p>
                <div className="grid grid-cols-3 gap-2 mt-3">
                  {[
                    { id: "tiny", label: "tiny", desc: lang === "ar" ? "الأسرع، دقة أقل" : "Fastest, less accurate" },
                    { id: "base", label: "base", desc: lang === "ar" ? "الموصى به للعربية" : "Recommended for Arabic" },
                    { id: "small", label: "small", desc: lang === "ar" ? "أدق، أبطأ وأكبر" : "More accurate, slower" },
                  ].map((opt) => (
                    <button
                      key={opt.id}
                      onClick={() => handleSttModelChange(opt.id)}
                      className={`p-2.5 rounded-xl border text-start transition ${
                        currentSttModel === opt.id
                          ? "bg-sky-500/20 border-sky-500 text-sky-300 font-bold"
                          : isLight
                            ? "bg-white border-slate-200 text-slate-700 hover:bg-slate-100"
                            : "bg-slate-800/80 border-slate-700/60 text-slate-400 hover:text-slate-200"
                      }`}
                    >
                      <div dir="ltr" className="text-xs font-mono text-start">{opt.label}</div>
                      <div className="text-[10px] text-slate-400 mt-0.5">{opt.desc}</div>
                    </button>
                  ))}
                </div>
                {sttNotice && (
                  <p className="mt-2.5 text-xs text-amber-300 leading-relaxed">{sttNotice}</p>
                )}
              </div>

              {/* Wake word */}
              <div
                className={`p-4 rounded-xl border ${
                  isLight ? "bg-slate-50 border-slate-200" : "bg-slate-900/60 border-slate-800"
                }`}
              >
                <div className="flex items-center justify-between gap-3">
                  <div>
                    <h3 className="text-xs font-bold text-slate-200 flex items-center gap-2">
                      <Radio className={`w-4 h-4 ${wakeStatus?.is_running ? "text-cyan-400 animate-pulse" : "text-slate-500"}`} />
                      {lang === "ar" ? "كلمة النداء" : "Wake word"}
                    </h3>
                    <p className="text-xs text-slate-400 mt-1 leading-relaxed">
                      {wakeStatus
                        ? wakeStatus.is_running
                          ? lang === "ar"
                            ? `مفعّلة الآن — قل «${wakeStatus.active_model.replace(/_/g, " ")}» لبدء الاستماع.`
                            : `On now — say "${wakeStatus.active_model.replace(/_/g, " ")}" to start listening.`
                          : lang === "ar"
                            ? "متوقفة الآن. فعّلها ليبدأ الاستماع عند سماع كلمة النداء."
                            : "Off now. Turn it on to start listening when the wake word is heard."
                        : lang === "ar"
                          ? "تعذّر جلب حالة كلمة النداء من النواة بعد."
                          : "Could not fetch wake word status from the core yet."}
                    </p>
                  </div>
                  <button
                    type="button"
                    role="switch"
                    aria-checked={Boolean(wakeStatus?.is_running)}
                    disabled={wakeBusy || !wakeStatus}
                    onClick={handleToggleWake}
                    className={`relative w-11 h-6 rounded-full transition shrink-0 disabled:opacity-40 ${
                      wakeStatus?.is_running ? "bg-cyan-500" : "bg-slate-700"
                    }`}
                  >
                    <span
                      className={`absolute top-0.5 w-5 h-5 rounded-full bg-white shadow transition-all ${
                        wakeStatus?.is_running ? "start-[22px]" : "start-0.5"
                      }`}
                    />
                  </button>
                </div>

                <div className="mt-3 p-3 rounded-lg bg-amber-500/10 border border-amber-500/30 text-[11px] leading-relaxed text-amber-200">
                  {lang === "ar"
                    ? "تنبيه صريح: كلمة النداء الحالية إنجليزية، والنداء بالعربية غير متاح حالياً في النواة. لا تعتمد على مناداته بالعربية؛ استخدم زر المايك أو مسافة مطولة بدلاً من ذلك."
                    : "Please note: the current wake word is English; an Arabic wake word is not available in the core right now. Use the mic button or hold Space instead."}
                  {wakeStatus && wakeStatus.available_models.length > 0 && (
                    <span className="block mt-1 text-amber-200/70">
                      {lang === "ar" ? "الموديلات المتاحة من النواة: " : "Models available from the core: "}
                      <span dir="ltr" className="font-mono">
                        {wakeStatus.available_models.join(", ")}
                      </span>
                    </span>
                  )}
                </div>

                <div className="mt-3">
                  <div className="flex items-center justify-between text-xs text-slate-300 mb-1.5">
                    <span>{lang === "ar" ? "حساسية الالتقاط" : "Detection sensitivity"}</span>
                    <span dir="ltr" className="font-mono text-sky-300">
                      {wakeThreshold !== null ? wakeThreshold.toFixed(2) : "—"}
                    </span>
                  </div>
                  <input
                    type="range"
                    min={0.1}
                    max={0.9}
                    step={0.05}
                    disabled={!wakeStatus}
                    value={wakeThreshold ?? 0.5}
                    onChange={(e) => setWakeThreshold(Number(e.target.value))}
                    onMouseUp={(e) => handleWakeThresholdCommit(Number((e.target as HTMLInputElement).value))}
                    onTouchEnd={(e) => handleWakeThresholdCommit(Number((e.target as HTMLInputElement).value))}
                    onKeyUp={(e) => handleWakeThresholdCommit(Number((e.target as HTMLInputElement).value))}
                    className="w-full accent-sky-500 disabled:opacity-40"
                    aria-label={lang === "ar" ? "حساسية كلمة النداء" : "Wake word sensitivity"}
                  />
                  <p className="text-[11px] text-slate-500 leading-relaxed">
                    {lang === "ar"
                      ? "قيمة أعلى = التقاط أصعب وإنذارات كاذبة أقل. تُحفظ في النواة عند ترك المنزلق."
                      : "Higher = harder to trigger, fewer false alarms. Saved in the core when you release the slider."}
                  </p>
                </div>
                {wakeNotice && (
                  <p className="mt-2.5 text-xs text-sky-300 leading-relaxed">{wakeNotice}</p>
                )}
              </div>

              {/* Auto Speak Toggle */}
              <div
                className={`p-4 rounded-xl border flex items-center justify-between ${
                  isLight ? "bg-slate-50 border-slate-200" : "bg-slate-900/60 border-slate-800"
                }`}
              >
                <div>
                  <h3 className="text-xs font-bold text-slate-200 flex items-center gap-2">
                    <Volume2 className="w-4 h-4 text-sky-400" />
                    <span>{lang === "ar" ? "الرد الصوتي التلقائي" : "Auto Voice Response"}</span>
                  </h3>
                  <p className="text-xs text-slate-400 mt-0.5">
                    {lang === "ar"
                      ? "قراءة ردود وإجابات المساعد صوتياً بالكامل تلقائياً عند انتهاء الكتابة"
                      : "Automatically speak out AI responses using natural neural voice synthesis"}
                  </p>
                </div>
                <input
                  type="checkbox"
                  checked={localSettings.auto_speak}
                  onChange={(e) => handleSaveField("auto_speak", e.target.checked)}
                  className="w-4 h-4 rounded text-sky-500 cursor-pointer"
                />
              </div>

              {/* Speech Speed Slider */}
              <div
                className={`p-4 rounded-xl border ${
                  isLight ? "bg-slate-50 border-slate-200" : "bg-slate-900/60 border-slate-800"
                }`}
              >
                <div className="flex items-center justify-between mb-2">
                  <h3 className="text-xs font-bold text-slate-200">
                    {lang === "ar" ? "سرعة التحدث (Speech Rate)" : "Speech Rate Speed"}
                  </h3>
                  <span className="text-xs font-mono text-sky-400 font-bold">{localSettings.tts_rate}</span>
                </div>
                <div className="grid grid-cols-4 gap-2 mt-2">
                  {[
                    { val: "-15%", label: "هادئ (-15%)" },
                    { val: "+0%", label: "طبيعي (0%)" },
                    { val: "+15%", label: "سريع (+15%)" },
                    { val: "+30%", label: "أسرع (+30%)" },
                  ].map((r) => (
                    <button
                      key={r.val}
                      onClick={() => handleSaveField("tts_rate", r.val)}
                      className={`p-2 rounded-lg text-xs border transition ${
                        localSettings.tts_rate === r.val
                          ? "bg-sky-500/20 border-sky-500 text-sky-300 font-bold"
                          : isLight
                          ? "bg-white border-slate-200 text-slate-700"
                          : "bg-slate-800 border-slate-700 text-slate-400"
                      }`}
                    >
                      {r.label}
                    </button>
                  ))}
                </div>
              </div>

              {/* Voice Catalog Selector */}
              <div
                className={`p-4 rounded-xl border ${
                  isLight ? "bg-slate-50 border-slate-200" : "bg-slate-900/60 border-slate-800"
                }`}
              >
                <h3 className="text-xs font-bold uppercase tracking-wider text-sky-400 mb-1">
                  {lang === "ar" ? "اختيار الصوت العصبي المفضل" : "Select Active Neural Voice"}
                </h3>
                <p className="text-xs text-slate-400 mb-3">
                  {lang === "ar"
                    ? "اختر الصوت المفضل واضغط على زر الاستماع لتجربة العينة الصوتية مباشرة"
                    : "Select your preferred neural voice. Click the play button to preview live audio"}
                </p>

                <div className="space-y-2 max-h-60 overflow-y-auto pr-1">
                  {voices.map((voice) => {
                    const isSelected = localSettings.tts_voice === voice.id;
                    const isPlaying = isPlayingPreview === voice.id;
                    const isArabic = voice.lang.startsWith("ar");

                    return (
                      <div
                        key={voice.id}
                        className={`flex items-center justify-between p-2.5 rounded-xl border transition ${
                          isSelected
                            ? "bg-sky-500/15 border-sky-500/50"
                            : isLight
                            ? "bg-white border-slate-200 hover:bg-slate-50"
                            : "bg-slate-800/60 border-slate-700/50 hover:bg-slate-800"
                        }`}
                      >
                        <div
                          className="flex-1 cursor-pointer"
                          onClick={() => handleSaveField("tts_voice", voice.id)}
                        >
                          <div className="flex items-center gap-2">
                            <span className="text-xs font-semibold text-slate-200">
                              {lang === "ar" ? voice.name : voice.name_en}
                            </span>
                            <span
                              className={`text-[9px] px-1.5 py-0.5 rounded font-mono ${
                                isArabic ? "bg-emerald-500/20 text-emerald-300" : "bg-sky-500/20 text-sky-300"
                              }`}
                            >
                              {voice.gender === "Male" ? "ذكوري" : "أنثوي"}
                            </span>
                          </div>
                          <p className="text-[10px] text-slate-400 font-mono mt-0.5">{voice.lang_name}</p>
                        </div>

                        <div className="flex items-center gap-2">
                          <button
                            onClick={() => handleTestVoice(voice.id)}
                            disabled={isPlaying}
                            className={`p-1.5 rounded-lg border text-xs flex items-center gap-1 transition ${
                              isPlaying
                                ? "bg-amber-500/20 border-amber-500 text-amber-300 animate-pulse"
                                : isLight
                                ? "bg-slate-100 hover:bg-slate-200 border-slate-300 text-slate-700"
                                : "bg-slate-700 hover:bg-slate-600 border-slate-600 text-slate-200"
                            }`}
                            title="Play sample preview"
                          >
                            {isPlaying ? <Square className="w-3.5 h-3.5 fill-current" /> : <Play className="w-3.5 h-3.5 fill-current" />}
                            <span className="text-[10px]">{isPlaying ? "تشغيل..." : "تجربة"}</span>
                          </button>

                          <button
                            onClick={() => handleSaveField("tts_voice", voice.id)}
                            className={`p-1.5 rounded-lg border text-xs transition ${
                              isSelected
                                ? "bg-sky-500 border-sky-400 text-white"
                                : isLight
                                ? "bg-white border-slate-200 text-slate-400 hover:text-slate-600"
                                : "bg-slate-800 border-slate-700 text-slate-400 hover:text-slate-200"
                            }`}
                            title={isSelected ? "Selected" : "Select voice"}
                          >
                            <Check className="w-3.5 h-3.5" />
                          </button>
                        </div>
                      </div>
                    );
                  })}
                </div>
              </div>
            </div>
          )}

          {/* TAB 3: QUICK ACTIONS */}
          {activeTab === "actions" && (
            <div className="space-y-4">
              <div className="flex items-center justify-between">
                <div>
                  <h3 className="text-xs font-bold uppercase tracking-wider text-sky-400">
                    {lang === "ar" ? "أزرار الشاشة الرئيسية الافتراضية" : "Welcome Quick Actions"}
                  </h3>
                  <p className="text-xs text-slate-400 mt-0.5">
                    {lang === "ar"
                      ? "اختر الأزرار التي تظهر عند فتح الواجهة أو أضف اختصاراتك الخاصة"
                      : "Toggle or add shortcuts shown on the initial welcome companion screen"}
                  </p>
                </div>
                <button
                  onClick={() => setShowAddAction(!showAddAction)}
                  className="flex items-center gap-1 px-2.5 py-1 rounded-lg bg-sky-500 hover:bg-sky-400 text-white text-xs font-medium transition"
                >
                  <Plus className="w-3.5 h-3.5" />
                  <span>{lang === "ar" ? "إضافة اختصار" : "Add Action"}</span>
                </button>
              </div>

              {/* Add Custom Action Form */}
              {showAddAction && (
                <div
                  className={`p-4 rounded-xl border space-y-3 ${
                    isLight ? "bg-sky-50 border-sky-200" : "bg-sky-950/20 border-sky-800/40"
                  }`}
                >
                  <h4 className="text-xs font-bold text-sky-300">
                    {lang === "ar" ? "إضافة بطاقة سريعة جديدة" : "Add New Quick Action"}
                  </h4>
                  <div className="grid grid-cols-2 gap-2">
                    <input
                      type="text"
                      placeholder={lang === "ar" ? "عنوان الزر (مثال: فتح تيليجرام)" : "Title (e.g. Open Telegram)"}
                      value={newActionTitle}
                      onChange={(e) => setNewActionTitle(e.target.value)}
                      className={`p-2 rounded-lg text-xs border outline-none ${
                        isLight ? "bg-white border-slate-300 text-slate-800" : "bg-slate-900 border-slate-700 text-slate-200"
                      }`}
                    />
                    <input
                      type="text"
                      placeholder={lang === "ar" ? "الأمر المطلوب تنفيذه" : "Voice/Command to execute"}
                      value={newActionCommand}
                      onChange={(e) => setNewActionCommand(e.target.value)}
                      className={`p-2 rounded-lg text-xs border outline-none ${
                        isLight ? "bg-white border-slate-300 text-slate-800" : "bg-slate-900 border-slate-700 text-slate-200"
                      }`}
                    />
                  </div>
                  <div className="flex justify-end gap-2">
                    <button
                      onClick={() => setShowAddAction(false)}
                      className="px-3 py-1 rounded-lg text-xs text-slate-400 hover:text-slate-200"
                    >
                      إلغاء
                    </button>
                    <button
                      onClick={handleAddAction}
                      className="px-3 py-1 rounded-lg text-xs bg-sky-500 hover:bg-sky-400 text-white font-medium"
                    >
                      حفظ الاختصار
                    </button>
                  </div>
                </div>
              )}

              {/* Actions List */}
              <div className="space-y-2">
                {(localSettings.quick_actions || []).map((act) => (
                  <div
                    key={act.id}
                    className={`flex items-center justify-between p-3 rounded-xl border transition ${
                      act.enabled
                        ? isLight
                          ? "bg-white border-slate-200"
                          : "bg-slate-900/60 border-slate-800"
                        : "opacity-40 bg-slate-950/40 border-slate-800/40"
                    }`}
                  >
                    <div className="flex items-center gap-3">
                      <input
                        type="checkbox"
                        checked={act.enabled}
                        onChange={() => handleToggleAction(act.id)}
                        className="w-4 h-4 rounded text-sky-500 cursor-pointer"
                      />
                      <div>
                        <div className="text-xs font-semibold text-slate-200">
                          {lang === "ar" ? act.title_ar || act.title : act.title}
                        </div>
                        <div className="text-[10px] text-slate-400 font-mono mt-0.5">{act.command}</div>
                      </div>
                    </div>

                    <button
                      onClick={() => handleDeleteAction(act.id)}
                      className="p-1 rounded text-slate-400 hover:text-rose-400 transition"
                      title="Delete action"
                    >
                      <Trash2 className="w-3.5 h-3.5" />
                    </button>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* TAB 4: SYSTEM & DATA */}
          {activeTab === "system" && (
            <div className="space-y-4">
              {/* Customizable Global Hotkey */}
              <div
                className={`p-4 rounded-xl border space-y-3 ${
                  isLight ? "bg-slate-50 border-slate-200" : "bg-slate-900/60 border-slate-800"
                }`}
              >
                <div className="flex items-center justify-between">
                  <div className="flex items-center gap-2">
                    <Keyboard className="w-4 h-4 text-sky-400" />
                    <div>
                      <h3 className="text-xs font-bold uppercase tracking-wider text-sky-400">
                        {lang === "ar" ? "مفتاح الاختصار العام (Global Shortcut)" : "Global Summon Hotkey"}
                      </h3>
                      <p className="text-xs text-slate-400 mt-0.5">
                        {lang === "ar"
                          ? "اختر الاختصار الذي يُظهر أو يُخفي التطبيق فورياً من أي نافذة"
                          : "Change the system-wide shortcut to summon/dismiss Aegis AI"}
                      </p>
                    </div>
                  </div>
                  <div className="flex items-center gap-2">
                    <kbd className="px-2.5 py-1 rounded bg-sky-500/20 border border-sky-500/40 text-sky-300 font-mono text-xs font-bold shadow-inner">
                      {localSettings.global_hotkey || "Alt+Space"}
                    </kbd>
                  </div>
                </div>

                {/* Preset Options Grid */}
                <div>
                  <div className="text-[11px] font-semibold text-slate-400 mb-1.5">
                    {lang === "ar" ? "اختصارات جاهزة وموصى بها:" : "Recommended Presets:"}
                  </div>
                  <div className="grid grid-cols-2 sm:grid-cols-3 gap-1.5">
                    {[
                      { id: "Alt+Space", label: "Alt + Space", desc: "Spotlight (الافتراضي)" },
                      { id: "Ctrl+Space", label: "Ctrl + Space", desc: "سريع ومألوف" },
                      { id: "Ctrl+Shift+A", label: "Ctrl + Shift + A", desc: "Aegis AI" },
                      { id: "Alt+Shift+A", label: "Alt + Shift + A", desc: "سهل الوصول" },
                      { id: "Ctrl+Alt+Space", label: "Ctrl + Alt + Space", desc: "ثلاثي فريد" },
                      { id: "F4", label: "F4", desc: "مفتاح وظيفي" },
                    ].map((hk) => {
                      const isSelected = (localSettings.global_hotkey || "Alt+Space") === hk.id;
                      return (
                        <button
                          key={hk.id}
                          onClick={() => {
                            handleSaveField("global_hotkey", hk.id);
                            setHotkeySavedNotice(true);
                            setTimeout(() => setHotkeySavedNotice(false), 3000);
                          }}
                          className={`p-2 rounded-lg border text-left transition ${
                            isSelected
                              ? "bg-sky-500/20 border-sky-500 text-sky-300 font-bold"
                              : isLight
                              ? "bg-white border-slate-200 text-slate-700 hover:bg-slate-100"
                              : "bg-slate-800/80 border-slate-700/60 text-slate-400 hover:text-slate-200"
                          }`}
                        >
                          <div className="text-xs font-mono">{hk.label}</div>
                          <div className="text-[10px] text-slate-400 truncate mt-0.5">{hk.desc}</div>
                        </button>
                      );
                    })}
                  </div>
                </div>

                {/* Custom Shortcut Recorder */}
                <div
                  className={`p-3 rounded-lg border flex items-center justify-between gap-3 ${
                    isRecordingHotkey
                      ? "bg-sky-500/15 border-sky-500 animate-pulse"
                      : isLight
                      ? "bg-white border-slate-200"
                      : "bg-slate-950/40 border-slate-800"
                  }`}
                >
                  <div className="flex-1">
                    <div className="text-xs font-semibold text-slate-200">
                      {lang === "ar" ? "تسجيل اختصار مخصص:" : "Record Custom Shortcut:"}
                    </div>
                    <div className="text-[10px] text-slate-400 mt-0.5">
                      {isRecordingHotkey
                        ? lang === "ar"
                          ? "اضغط المفاتيح المطلوبة الآن معاً على لوحة المفاتيح..."
                          : "Press your desired key combination now..."
                        : lang === "ar"
                        ? "انقر لتسجيل أي تركيبة مفاتيح مخصصة تناسبك"
                        : "Click button and press your preferred keys"}
                    </div>
                  </div>

                  {isRecordingHotkey ? (
                    <input
                      type="text"
                      autoFocus
                      readOnly
                      onKeyDown={handleRecordKeyDown}
                      onBlur={() => setIsRecordingHotkey(false)}
                      placeholder={lang === "ar" ? "اضغط المفاتيح..." : "Press keys..."}
                      className="px-3 py-1.5 rounded-lg text-xs font-mono font-bold bg-sky-950 border border-sky-500 text-sky-300 text-center outline-none animate-pulse w-36"
                    />
                  ) : (
                    <button
                      onClick={() => setIsRecordingHotkey(true)}
                      className="px-3 py-1.5 rounded-lg text-xs font-medium bg-slate-800 hover:bg-slate-700 border border-slate-700 text-slate-200 transition"
                    >
                      {lang === "ar" ? "تسجيل اختصار" : "Record Shortcut"}
                    </button>
                  )}
                </div>

                {/* Instant Feedback Notice */}
                {hotkeySavedNotice && (
                  <div className="flex items-center gap-1.5 text-xs text-emerald-400 font-medium">
                    <Check className="w-3.5 h-3.5" />
                    <span>
                      {lang === "ar"
                        ? "حُفظ الاختصار في النواة. إن لم يعمل فوراً، أعد تشغيل التطبيق ليُفعَّل."
                        : "Shortcut saved in the core. If it does not work immediately, restart the app to activate it."}
                    </span>
                  </div>
                )}
              </div>

              
              {developerMode && (
              <>
              {/* One-Click Installer Packager (developer mode only) */}
              <div
                className={`p-4 rounded-xl border space-y-3 ${
                  isLight ? "bg-slate-50 border-slate-200" : "bg-slate-900/60 border-slate-800"
                }`}
              >
                <div className="flex items-center justify-between">
                  <div className="flex items-center gap-2">
                    <Package className="w-4 h-4 text-sky-400" />
                    <div>
                      <h3 className="text-xs font-bold uppercase tracking-wider text-sky-400">
                        {lang === "ar"
                          ? "إنشاء ملف تثبيت تلقائي بنقرة واحدة (One-Click Installer)"
                          : "One-Click Windows Installer Packager"}
                      </h3>
                      <p className="text-xs text-slate-400 mt-0.5">
                        {lang === "ar"
                          ? "توليد ملف تثبيت ويندوز ذاتي التشغيل (AegisAI-Setup.exe) مدمج به كافة الملفات واختصارات سطح المكتب"
                          : "Compile a self-contained standalone Windows setup executable with desktop shortcuts"}
                      </p>
                    </div>
                  </div>
                  {installerStatus?.available && (
                    <span className="px-2 py-0.5 rounded text-[10px] font-mono font-bold bg-emerald-500/20 text-emerald-300 border border-emerald-500/30">
                      v{installerStatus.version} • {installerStatus.size_mb} MB
                    </span>
                  )}
                </div>

                {/* Status & Details */}
                {installerStatus?.available && (
                  <div
                    className={`p-3 rounded-lg border text-xs font-mono space-y-1.5 ${
                      isLight ? "bg-white border-slate-200 text-slate-700" : "bg-slate-950/50 border-slate-800 text-slate-300"
                    }`}
                  >
                    <div className="flex items-center justify-between">
                      <span className="text-slate-400">اسم الملف:</span>
                      <span className="text-sky-400 font-bold">{installerStatus.file_name}</span>
                    </div>
                    <div className="flex items-center justify-between">
                      <span className="text-slate-400">الحجم:</span>
                      <span>{installerStatus.size_mb} MB ({installerStatus.size_bytes.toLocaleString()} bytes)</span>
                    </div>
                    {installerStatus.sha256 && (
                      <div className="flex items-center justify-between text-[10px] text-slate-400">
                        <span>SHA-256:</span>
                        <span className="truncate max-w-[240px] text-slate-500">{installerStatus.sha256}</span>
                      </div>
                    )}
                    {installerStatus.last_modified && (
                      <div className="flex items-center justify-between text-[10px] text-slate-400">
                        <span>آخر تحديث:</span>
                        <span>{installerStatus.last_modified}</span>
                      </div>
                    )}
                  </div>
                )}

                {installerError && (
                  <div className="p-2.5 rounded-lg bg-rose-950/40 border border-rose-800 text-rose-300 text-xs">
                    {installerError}
                  </div>
                )}

                {installerSuccess && (
                  <div className="flex items-center gap-1.5 text-xs text-emerald-400 font-medium">
                    <CheckCircle className="w-3.5 h-3.5" />
                    <span>
                      {lang === "ar"
                        ? "تم إنشاء ملف التثبيت التلقائي بنجاح في مجلد releases!"
                        : "One-Click installer built successfully in releases directory!"}
                    </span>
                  </div>
                )}

                {/* Action Buttons */}
                <div className="flex items-center gap-2 pt-1">
                  <button
                    onClick={handleBuildInstaller}
                    disabled={isBuildingInstaller}
                    className={`flex-1 flex items-center justify-center gap-2 py-2 px-3 rounded-lg text-xs font-bold transition shadow-sm ${
                      isBuildingInstaller
                        ? "bg-sky-700 text-sky-200 cursor-wait opacity-80"
                        : "bg-gradient-to-r from-sky-500 to-blue-600 hover:from-sky-400 hover:to-blue-500 text-white"
                    }`}
                  >
                    {isBuildingInstaller ? (
                      <>
                        <Loader2 className="w-3.5 h-3.5 animate-spin" />
                        <span>{lang === "ar" ? "جاري إنشاء ملف التثبيت..." : "Building Installer..."}</span>
                      </>
                    ) : (
                      <>
                        <Package className="w-3.5 h-3.5" />
                        <span>
                          {lang === "ar"
                            ? "إنشاء ملف تثبيت تلقائي بنقرة واحدة (Build Installer)"
                            : "Build One-Click Installer (.exe)"}
                        </span>
                      </>
                    )}
                  </button>

                  {installerStatus?.available && (
                    <>
                      <button
                        onClick={() => openInstallerFolder()}
                        title={lang === "ar" ? "فتح مجلد التثبيت" : "Open Folder"}
                        className="flex items-center gap-1.5 py-2 px-3 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-slate-200 text-xs font-medium transition"
                      >
                        <FolderOpen className="w-3.5 h-3.5 text-amber-400" />
                        <span>{lang === "ar" ? "فتح المجلد" : "Folder"}</span>
                      </button>
                      <button
                        onClick={() => launchInstaller()}
                        title={lang === "ar" ? "تشغيل المثبت الآن" : "Run Installer"}
                        className="flex items-center gap-1.5 py-2 px-3 rounded-lg bg-emerald-600/80 hover:bg-emerald-500 border border-emerald-500/40 text-white text-xs font-medium transition"
                      >
                        <Play className="w-3.5 h-3.5" />
                        <span>{lang === "ar" ? "تشغيل المثبت" : "Run Setup"}</span>
                      </button>
                    </>
                  )}
                </div>
              </div>
              </>
              )}

              {/* Clear History */}
              <div
                className={`p-4 rounded-xl border flex items-center justify-between ${
                  isLight ? "bg-rose-50 border-rose-200" : "bg-rose-950/20 border-rose-800/40"
                }`}
              >
                <div>
                  <h3 className="text-xs font-bold text-rose-300">
                    {lang === "ar" ? "مسح سجل المحادثة للجلسة الحالية" : "Clear Chat History"}
                  </h3>
                  <p className="text-xs text-slate-400 mt-0.5">
                    {lang === "ar"
                      ? "حذف جميع الرسائل والعمليات السابقة وبدء شاشة نظيفة جديدة"
                      : "Permanently delete messages and tool cards for the active session"}
                  </p>
                </div>
                <button
                  onClick={handleClearHistory}
                  className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-rose-600 hover:bg-rose-500 text-white text-xs font-medium transition"
                >
                  <RotateCcw className="w-3.5 h-3.5" />
                  <span>{clearSuccess ? "تم المسح!" : lang === "ar" ? "مسح السجل" : "Clear History"}</span>
                </button>
              </div>
            </div>
          )}
        </div>

        {/* Footer */}
        <div
          className={`flex items-center justify-between px-5 py-3 border-t shrink-0 ${
            isLight ? "bg-slate-50 border-slate-200" : "bg-slate-900 border-slate-800"
          }`}
        >
          <span className="text-[11px] text-slate-400 font-mono">
            Aegis AI v2.1.0
          </span>
          <button
            onClick={onClose}
            className="px-4 py-1.5 rounded-lg bg-sky-500 hover:bg-sky-400 text-white text-xs font-semibold transition"
          >
            {lang === "ar" ? "تم وحفظ" : "Done"}
          </button>
        </div>
      </div>
    </div>
  );
};
export default SettingsModal;

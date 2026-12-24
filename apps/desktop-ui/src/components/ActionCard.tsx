import React, { useState } from "react";
import {
  Terminal,
  CheckCircle2,
  XCircle,
  Loader2,
  Globe,
  AppWindow,
  Volume2,
  Camera,
  Layers,
  Eye,
  ChevronDown,
  Ban,
  Clipboard,
  Clock,
} from "lucide-react";
import { ToolActivity } from "../types";
import { Lang, STRINGS } from "../i18n";
import { isArabicText } from "./MessageContent";

interface ActionCardProps {
  activity: ToolActivity;
  lang?: Lang;
}

const TOOL_TITLES: Record<string, { ar: string; en: string }> = {
  open_url: { ar: "فتح موقع", en: "Open website" },
  launch_application: { ar: "تشغيل تطبيق", en: "Launch app" },
  control_volume: { ar: "التحكم بالصوت", en: "Volume" },
  analyze_screen: { ar: "قراءة الشاشة", en: "Read screen" },
  capture_screen: { ar: "لقطة شاشة", en: "Screenshot" },
  minimize_all_windows: { ar: "إظهار سطح المكتب", en: "Show desktop" },
  get_clipboard: { ar: "قراءة الحافظة", en: "Read clipboard" },
  set_clipboard: { ar: "الكتابة في الحافظة", en: "Write clipboard" },
  create_timer: { ar: "ضبط مؤقّت", en: "Set timer" },
  create_reminder: { ar: "إنشاء تنبيه", en: "Create reminder" },
  control_media: { ar: "التحكم بالوسائط", en: "Media control" },
};

function toolIcon(name: string) {
  const cls = "w-4 h-4";
  switch (name) {
    case "open_url":
      return <Globe className={`${cls} text-sky-400`} />;
    case "launch_application":
      return <AppWindow className={`${cls} text-emerald-400`} />;
    case "control_volume":
    case "control_media":
      return <Volume2 className={`${cls} text-violet-400`} />;
    case "analyze_screen":
      return <Eye className={`${cls} text-sky-400`} />;
    case "capture_screen":
      return <Camera className={`${cls} text-amber-400`} />;
    case "minimize_all_windows":
      return <Layers className={`${cls} text-indigo-400`} />;
    case "get_clipboard":
    case "set_clipboard":
      return <Clipboard className={`${cls} text-emerald-400`} />;
    case "create_timer":
    case "create_reminder":
      return <Clock className={`${cls} text-amber-400`} />;
    default:
      return <Terminal className={`${cls} text-cyan-400`} />;
  }
}

function argSummary(args: Record<string, unknown>): string {
  const preferred = ["url", "app_name", "query", "title", "action", "text", "path"];
  for (const key of preferred) {
    const v = args?.[key];
    if (typeof v === "string" && v.trim()) return v;
    if (typeof v === "number") return String(v);
  }
  const first = Object.values(args || {}).find(
    (v) => typeof v === "string" && v.trim()
  );
  return typeof first === "string" ? first : "";
}

/**
 * One executed (or running) tool, with the core's own honest result:
 * success shows its message, failure shows its error — never a fake tick.
 */
export const ActionCard: React.FC<ActionCardProps> = ({ activity, lang = "ar" }) => {
  const [showDetails, setShowDetails] = useState(false);
  const t = STRINGS[lang];
  const title =
    TOOL_TITLES[activity.toolName]?.[lang] ??
    activity.toolName.replace(/_/g, " ");
  const summary = argSummary(activity.arguments || {});
  const resultMessage =
    activity.status === "error"
      ? activity.result?.error || activity.result?.message
      : activity.result?.message;

  const statusBadge = () => {
    switch (activity.status) {
      case "pending":
        return (
          <span className="flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-amber-500/10 text-amber-300 border border-amber-500/25 text-[11px] font-medium whitespace-nowrap">
            <Loader2 className="w-3.5 h-3.5 animate-spin" />
            {t.toolRunning}
          </span>
        );
      case "success":
        return (
          <span className="flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-emerald-500/10 text-emerald-300 border border-emerald-500/25 text-[11px] font-medium whitespace-nowrap">
            <CheckCircle2 className="w-3.5 h-3.5" />
            {t.toolSuccess}
          </span>
        );
      case "error":
        return (
          <span className="flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-rose-500/10 text-rose-300 border border-rose-500/25 text-[11px] font-medium whitespace-nowrap">
            <XCircle className="w-3.5 h-3.5" />
            {t.toolFailed}
          </span>
        );
      case "cancelled":
        return (
          <span className="flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-slate-500/10 text-slate-400 border border-slate-500/25 text-[11px] font-medium whitespace-nowrap">
            <Ban className="w-3.5 h-3.5" />
            {t.cancelled}
          </span>
        );
      default:
        return null;
    }
  };

  return (
    <div className="aegis-rise my-2 px-3.5 py-3 rounded-2xl bg-slate-900/55 border border-slate-700/50 backdrop-blur-md shadow-sm">
      <div className="flex items-center justify-between gap-3">
        <div className="flex items-center gap-2.5 min-w-0">
          <div className="p-2 rounded-xl bg-slate-800/80 border border-slate-700/50 shrink-0">
            {toolIcon(activity.toolName)}
          </div>
          <div className="min-w-0">
            <div className="font-semibold text-[13px] text-slate-100 truncate">{title}</div>
            {summary && (
              <p
                dir={isArabicText(summary) ? "rtl" : "ltr"}
                className="text-xs text-sky-300/90 mt-0.5 truncate max-w-[320px]"
              >
                {summary}
              </p>
            )}
          </div>
        </div>
        <div className="flex items-center gap-1.5 shrink-0">
          {statusBadge()}
          <button
            onClick={() => setShowDetails((v) => !v)}
            className="p-1.5 rounded-lg text-slate-400 hover:text-slate-100 hover:bg-slate-800 transition"
            title={t.toolDetails}
            aria-expanded={showDetails}
          >
            <ChevronDown
              className={`w-4 h-4 transition-transform ${showDetails ? "rotate-180" : ""}`}
            />
          </button>
        </div>
      </div>

      {resultMessage && activity.status !== "pending" && (
        <p
          dir={isArabicText(String(resultMessage)) ? "rtl" : "ltr"}
          className={`mt-2 text-[13px] leading-relaxed ${
            activity.status === "error" ? "text-rose-200" : "text-slate-300"
          }`}
        >
          {String(resultMessage)}
        </p>
      )}

      {activity.toolName === "analyze_screen" && Boolean(activity.result?.active_window) && (
        <div className="mt-2 pt-2 border-t border-slate-800/80 flex items-center justify-between gap-2 text-[11px] text-slate-400">
          <span className="flex items-center gap-1.5 min-w-0">
            <AppWindow className="w-3.5 h-3.5 shrink-0" />
            <span dir="auto" className="truncate">
              {String(activity.result?.active_window)}
            </span>
          </span>
          {activity.result?.resolution ? (
            <span dir="ltr" className="font-mono shrink-0">
              {String(activity.result.resolution)}
            </span>
          ) : null}
        </div>
      )}

      {showDetails && (
        <pre
          dir="ltr"
          className="mt-2.5 pt-2.5 border-t border-slate-800/80 text-[11px] font-mono text-slate-400 bg-slate-950/50 p-2.5 rounded-xl overflow-x-auto text-left whitespace-pre-wrap break-all"
        >
          {JSON.stringify(
            { tool: activity.toolName, arguments: activity.arguments, result: activity.result },
            null,
            2
          )}
        </pre>
      )}
    </div>
  );
};

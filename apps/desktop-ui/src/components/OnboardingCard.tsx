import React, { useEffect, useState } from "react";
import {
  Sparkles,
  X,
  Cpu,
  Mic,
  Volume2,
  Radio,
  CheckCircle2,
  XCircle,
  AlertTriangle,
  Loader2,
  Keyboard,
  Lightbulb,
} from "lucide-react";
import { Lang, STRINGS } from "../i18n";
import { OnboardingStatus } from "../types";
import { fetchOnboardingStatus } from "../services/api";

interface Props {
  lang: Lang;
  onClose: () => void;
}

function StatusRow({
  icon,
  label,
  ok,
  warn,
  value,
}: {
  icon: React.ReactNode;
  label: string;
  ok: boolean;
  warn?: boolean;
  value: string;
}) {
  return (
    <div className="flex items-center justify-between gap-3 py-2 border-b border-slate-800/70 last:border-0">
      <span className="flex items-center gap-2 text-[13px] text-slate-300 min-w-0">
        <span className="text-sky-400 shrink-0">{icon}</span>
        <span className="truncate">{label}</span>
      </span>
      <span
        className={`flex items-center gap-1.5 text-[12px] font-medium text-end ${
          warn ? "text-amber-300" : ok ? "text-emerald-300" : "text-rose-300"
        }`}
      >
        {warn ? (
          <AlertTriangle className="w-3.5 h-3.5 shrink-0" />
        ) : ok ? (
          <CheckCircle2 className="w-3.5 h-3.5 shrink-0" />
        ) : (
          <XCircle className="w-3.5 h-3.5 shrink-0" />
        )}
        <span>{value}</span>
      </span>
    </div>
  );
}

/**
 * First-run welcome card. Everything shown comes from
 * GET /api/onboarding/status — if the core cannot answer, the card says so
 * instead of pretending everything is ready.
 */
export const OnboardingCard: React.FC<Props> = ({ lang, onClose }) => {
  const t = STRINGS[lang];
  const [status, setStatus] = useState<OnboardingStatus | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    // The core can take a while to boot on first run; retry for ~15s
    // before honestly reporting that the status could not be fetched.
    let alive = true;
    let timer: number | undefined;
    let attempts = 0;
    const attempt = () => {
      attempts += 1;
      fetchOnboardingStatus()
        .then((s) => alive && setStatus(s))
        .catch(() => {
          if (!alive) return;
          if (attempts >= 6) setFailed(true);
          else timer = window.setTimeout(attempt, 2500);
        });
    };
    attempt();
    return () => {
      alive = false;
      if (timer) window.clearTimeout(timer);
    };
  }, []);

  const hints = status ? (lang === "ar" ? status.hints_ar : status.hints_en) : [];
  const ollamaNoModels = Boolean(
    status && status.ollama_available && status.ollama_models.length === 0
  );

  return (
    <div className="absolute inset-0 z-40 flex items-center justify-center p-4 bg-slate-950/60 backdrop-blur-sm">
      <div className="aegis-rise w-full max-w-md max-h-full overflow-y-auto rounded-3xl bg-[#0e1626]/95 border border-slate-700/60 shadow-2xl p-5">
        <div className="flex items-start justify-between gap-3">
          <div className="flex items-center gap-3">
            <div className="w-10 h-10 rounded-2xl bg-gradient-to-tr from-sky-600 to-cyan-400 flex items-center justify-center shadow-lg shadow-sky-500/25 shrink-0">
              <Sparkles className="w-5 h-5 text-slate-950" />
            </div>
            <div>
              <h2 className="font-bold text-slate-50 text-[15px] leading-tight">
                {t.onboardingTitle}
              </h2>
              <p className="text-xs text-slate-400 mt-0.5">{t.tagline}</p>
            </div>
          </div>
          <button
            onClick={onClose}
            className="p-1.5 rounded-lg text-slate-400 hover:text-white hover:bg-slate-800 transition shrink-0"
            title={t.close}
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <div className="mt-4">
          {!status && !failed && (
            <div className="flex items-center gap-2 text-sm text-slate-300 py-3">
              <Loader2 className="w-4 h-4 animate-spin text-sky-400" />
              {t.onboardingLoading}
            </div>
          )}
          {failed && (
            <div className="flex items-start gap-2 text-[13px] leading-relaxed text-amber-200 bg-amber-500/10 border border-amber-500/30 rounded-2xl px-3.5 py-3">
              <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5" />
              <span>{t.onboardingUnavailable}</span>
            </div>
          )}
          {status && (
            <div>
              <StatusRow
                icon={<Cpu className="w-4 h-4" />}
                label={t.provider}
                ok={Boolean(status.provider)}
                value={status.provider || t.unavailable}
              />
              <StatusRow
                icon={<Cpu className="w-4 h-4" />}
                label={t.ollama}
                ok={status.ollama_available && !ollamaNoModels}
                warn={ollamaNoModels}
                value={
                  !status.ollama_available
                    ? t.ollamaDown
                    : ollamaNoModels
                      ? t.ollamaNoModels
                      : `${t.ollamaReady} · ${t.models}: ${status.ollama_models.join("، ")}`
                }
              />
              <StatusRow
                icon={<Mic className="w-4 h-4" />}
                label={t.stt}
                ok={status.stt_available}
                value={status.stt_available ? t.available : t.unavailable}
              />
              <StatusRow
                icon={<Volume2 className="w-4 h-4" />}
                label={t.tts}
                ok={status.tts_available}
                value={status.tts_available ? t.available : t.unavailable}
              />
              <StatusRow
                icon={<Radio className="w-4 h-4" />}
                label={t.wakewordLabel}
                ok={status.wakeword_available}
                value={status.wakeword_available ? t.available : t.unavailable}
              />
            </div>
          )}
        </div>

        {hints.length > 0 && (
          <div className="mt-4">
            <h3 className="flex items-center gap-1.5 text-[13px] font-semibold text-slate-200">
              <Lightbulb className="w-4 h-4 text-amber-400" />
              {t.nextSteps}
            </h3>
            <ul className="mt-1.5 space-y-1 text-[13px] text-slate-300 leading-relaxed list-disc ps-5 marker:text-sky-400">
              {hints.map((hint, i) => (
                <li key={i}>{hint}</li>
              ))}
            </ul>
          </div>
        )}

        <div className="mt-4 flex items-start gap-2 text-[12px] leading-relaxed text-slate-400 bg-slate-900/60 border border-slate-800 rounded-2xl px-3.5 py-2.5">
          <Keyboard className="w-4 h-4 shrink-0 mt-0.5 text-slate-500" />
          <span>
            <span className="font-semibold text-slate-300">{t.shortcutsTitle}: </span>
            {t.shortcutsBody}
          </span>
        </div>

        <button
          onClick={onClose}
          className="mt-4 w-full py-2.5 rounded-2xl bg-sky-500 hover:bg-sky-400 text-slate-950 font-semibold text-sm transition shadow-md shadow-sky-500/20"
        >
          {t.onboardingClose}
        </button>
      </div>
    </div>
  );
};

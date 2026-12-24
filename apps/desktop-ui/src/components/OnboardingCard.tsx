import React, { useCallback, useEffect, useRef, useState } from "react";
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
  Lightbulb,
  Download,
  RotateCcw,
} from "lucide-react";
import { Lang, STRINGS, providerLabel } from "../i18n";
import { OnboardingStatus, SttStatus } from "../types";
import { fetchHealth, fetchOnboardingStatus } from "../services/api";
import { ShortcutsCard } from "./ShortcutsCard";

interface Props {
  lang: Lang;
  onClose: () => void;
}

/** Calm polling budget before we honestly say the core is not answering. */
const POLL_INTERVAL_MS = 2000;
const LONG_WAIT_MS = 90_000;
const SLOW_HINT_MS = 20_000;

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
    <div className="flex items-center justify-between gap-3 py-2.5 border-b border-slate-800/70 last:border-0">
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

function formatBytes(bytes?: number): string {
  if (!bytes || bytes <= 0) return "";
  if (bytes >= 1024 * 1024 * 1024) return `${(bytes / (1024 * 1024 * 1024)).toFixed(2)} GB`;
  return `${(bytes / (1024 * 1024)).toFixed(0)} MB`;
}

/** Non-blocking voice-model download progress, exactly as the core reports it. */
export const SttDownloadProgress: React.FC<{ lang: Lang; stt: SttStatus }> = ({
  lang,
  stt,
}) => {
  const t = STRINGS[lang];
  const bytes =
    stt.downloadedBytes && stt.totalBytes
      ? `${formatBytes(stt.downloadedBytes)} / ${formatBytes(stt.totalBytes)}`
      : "";
  return (
    <div className="rounded-2xl bg-sky-950/50 border border-sky-500/30 px-3.5 py-3">
      <div className="flex items-center gap-2 text-[13px] text-sky-100">
        <Download className="w-4 h-4 text-sky-400 shrink-0 animate-pulse" />
        <span className="flex-1">
          {stt.percent !== undefined ? t.sttDownloading : t.sttPreparing}
          {stt.model ? (
            <span dir="ltr" className="text-sky-300/80 font-mono text-[11px]">
              {" "}
              · {stt.model}
            </span>
          ) : null}
        </span>
        {stt.percent !== undefined && (
          <span dir="ltr" className="font-mono text-xs font-bold text-sky-300 shrink-0">
            {Math.round(stt.percent)}%
          </span>
        )}
      </div>
      <div
        className="mt-2 h-2 rounded-full bg-slate-950/70 overflow-hidden"
        role="progressbar"
        aria-valuenow={stt.percent !== undefined ? Math.round(stt.percent) : undefined}
        aria-valuemin={0}
        aria-valuemax={100}
      >
        {stt.percent !== undefined ? (
          <div
            className="h-full rounded-full bg-gradient-to-l from-sky-400 to-emerald-400 transition-all duration-500"
            style={{ width: `${Math.max(2, stt.percent)}%` }}
          />
        ) : (
          <div className="h-full w-full aegis-shimmer" />
        )}
      </div>
      <p className="mt-1.5 text-[11px] leading-relaxed text-sky-200/70">
        {t.sttDownloadingHint}
        {bytes ? (
          <span dir="ltr" className="font-mono">
            {" "}
            ({bytes})
          </span>
        ) : null}
      </p>
    </div>
  );
};

/**
 * First-run welcome card.
 *
 * The frozen core can take a long while to boot (and may download the
 * voice model on first run), so while it is still coming up this card
 * polls quietly with a calm "preparing" state — no scary warning. Only
 * after a genuinely long wait (90s with no answer at all) does it say
 * so, with a retry button. Closing is always possible; preparation
 * continues in the background.
 */
export const OnboardingCard: React.FC<Props> = ({ lang, onClose }) => {
  const t = STRINGS[lang];
  const [status, setStatus] = useState<OnboardingStatus | null>(null);
  const [sttStatus, setSttStatus] = useState<SttStatus | undefined>(undefined);
  const [failed, setFailed] = useState(false);
  const [slow, setSlow] = useState(false);
  const [runId, setRunId] = useState(0);
  const startedAtRef = useRef(Date.now());

  const retry = useCallback(() => {
    setFailed(false);
    setSlow(false);
    setStatus(null);
    startedAtRef.current = Date.now();
    setRunId((v) => v + 1);
  }, []);

  useEffect(() => {
    let alive = true;
    let timer: number | undefined;
    startedAtRef.current = Date.now();

    const poll = async () => {
      if (!alive) return;
      const elapsed = Date.now() - startedAtRef.current;
      if (elapsed > SLOW_HINT_MS) setSlow(true);

      // Health first: it answers earliest and carries stt_status progress.
      let healthStt: SttStatus | undefined;
      try {
        const health = await fetchHealth();
        if (!alive) return;
        healthStt = health.stt_status;
        if (healthStt) setSttStatus(healthStt);
      } catch {
        /* core still booting — stay calm and keep polling */
      }

      try {
        const s = await fetchOnboardingStatus();
        if (!alive) return;
        setStatus(s);
        if (!healthStt && s.stt_status) setSttStatus(s.stt_status);
        // Keep refreshing only while the voice model is still downloading,
        // so the progress bar is live without blocking anything.
        const downloading = (s.stt_status?.downloading ?? false) || !s.stt_available;
        if (downloading && elapsed < LONG_WAIT_MS * 4) {
          timer = window.setTimeout(poll, 3000);
        }
        return;
      } catch {
        if (!alive) return;
        if (elapsed >= LONG_WAIT_MS) {
          setFailed(true);
          return;
        }
        timer = window.setTimeout(poll, POLL_INTERVAL_MS);
      }
    };

    poll();
    return () => {
      alive = false;
      if (timer) window.clearTimeout(timer);
    };
  }, [runId]);

  const hints = status ? (lang === "ar" ? status.hints_ar : status.hints_en) : [];
  const ollamaNoModels = Boolean(
    status && status.ollama_available && status.ollama_models.length === 0
  );
  const sttDownloading = Boolean(sttStatus?.downloading);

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

        <div className="mt-4 space-y-3">
          {!status && !failed && (
            <div className="rounded-2xl bg-slate-900/60 border border-slate-800 px-4 py-4">
              <div className="flex items-center gap-2.5 text-sm text-slate-100">
                <Loader2 className="w-4 h-4 animate-spin text-sky-400 shrink-0" />
                {t.onboardingLoading}
              </div>
              <p className="mt-1.5 text-[12px] leading-relaxed text-slate-400">
                {slow ? t.onboardingPreparingLong : t.onboardingPreparingHint}
              </p>
              <div className="mt-3 h-1.5 rounded-full aegis-shimmer" aria-hidden="true" />
            </div>
          )}

          {failed && !status && (
            <div className="rounded-2xl bg-amber-500/10 border border-amber-500/30 px-3.5 py-3">
              <div className="flex items-start gap-2 text-[13px] leading-relaxed text-amber-200">
                <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5" />
                <span>{t.onboardingUnavailable}</span>
              </div>
              <button
                onClick={retry}
                className="mt-2.5 flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-amber-500/20 hover:bg-amber-500/30 border border-amber-500/40 text-amber-100 text-xs font-semibold transition"
              >
                <RotateCcw className="w-3.5 h-3.5" />
                {t.onboardingRetry}
              </button>
            </div>
          )}

          {sttDownloading && sttStatus && <SttDownloadProgress lang={lang} stt={sttStatus} />}

          {status && (
            <div>
              <StatusRow
                icon={<Cpu className="w-4 h-4" />}
                label={t.provider}
                ok={Boolean(status.provider)}
                value={providerLabel(status.provider, lang) || t.unavailable}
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
                warn={!status.stt_available && sttDownloading}
                value={
                  status.stt_available
                    ? t.available
                    : sttDownloading
                      ? t.sttPreparing
                      : t.unavailable
                }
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

        <div className="mt-4">
          <ShortcutsCard lang={lang} />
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

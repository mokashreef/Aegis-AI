import React from "react";

interface AudioWaveformProps {
  isActive: boolean;
  statusText?: string;
  /** Live mic level 0..1 — bars follow the voice when provided. */
  level?: number;
  tone?: "sky" | "rose" | "emerald" | "amber" | "violet";
}

const TONES = {
  sky: "bg-sky-400",
  rose: "bg-rose-400",
  emerald: "bg-emerald-400",
  amber: "bg-amber-400",
  violet: "bg-violet-400",
} as const;

const SCALES = [0.45, 0.8, 1, 0.6, 0.9, 0.55, 0.75];

/** Small animated voice waveform; honest idle state when inactive. */
export const AudioWaveform: React.FC<AudioWaveformProps> = ({
  isActive,
  statusText,
  level,
  tone = "sky",
}) => {
  return (
    <div className="flex items-center gap-2" aria-live="polite">
      <div className="flex items-center gap-[3px] h-5" aria-hidden="true">
        {SCALES.map((scale, idx) => {
          const driven =
            level !== undefined
              ? Math.max(3, Math.min(20, 3 + level * 26 * scale))
              : scale * 18;
          return (
            <span
              key={idx}
              className={`w-[3px] rounded-full ${TONES[tone]} transition-all duration-150 ${
                isActive && level === undefined ? "aegis-wave-bar" : ""
              } ${isActive ? "opacity-100" : "opacity-30"}`}
              style={{
                height: isActive ? `${driven}px` : "4px",
                animationDelay: `${idx * 110}ms`,
              }}
            />
          );
        })}
      </div>
      {statusText && (
        <span className="text-xs text-slate-300 whitespace-nowrap">{statusText}</span>
      )}
    </div>
  );
};

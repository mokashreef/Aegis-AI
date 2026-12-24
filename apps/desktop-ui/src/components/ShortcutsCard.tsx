import React from "react";
import { Keyboard } from "lucide-react";
import { Lang, STRINGS } from "../i18n";

/** Documented keyboard shortcuts, shared by onboarding and Settings. */
export const ShortcutsCard: React.FC<{ lang: Lang; summonHotkey?: string }> = ({
  lang,
  summonHotkey,
}) => {
  const t = STRINGS[lang];
  const rows: Array<[string, string]> = [
    ["Enter", t.shortcutSend],
    ["Shift + Enter", t.shortcutNewline],
    ["Esc", t.shortcutCancel],
    ["Ctrl + K", t.shortcutFocus],
    ["Ctrl + H", t.shortcutHistory],
    [lang === "ar" ? "مسافة (مطولة)" : "Space (hold)", t.shortcutTalk],
    [summonHotkey || "Alt + Space", t.shortcutSummon],
  ];
  return (
    <div className="rounded-2xl bg-slate-900/60 border border-slate-800 px-3.5 py-3">
      <h3 className="flex items-center gap-1.5 text-[13px] font-semibold text-slate-200">
        <Keyboard className="w-4 h-4 text-slate-500" />
        {t.shortcutsTitle}
      </h3>
      <ul className="mt-2 space-y-1.5">
        {rows.map(([keys, label]) => (
          <li key={keys} className="flex items-center justify-between gap-3 text-[12px]">
            <span className="text-slate-400 leading-relaxed">{label}</span>
            <kbd
              dir="ltr"
              className="shrink-0 px-2 py-0.5 rounded-md bg-slate-800 border border-slate-700/70 text-slate-200 font-mono text-[11px]"
            >
              {keys}
            </kbd>
          </li>
        ))}
      </ul>
    </div>
  );
};

import React from "react";
import { History, Plus, Trash2, X, MessageSquare } from "lucide-react";
import { Lang, STRINGS } from "../i18n";
import { StoredSession } from "../services/uiStore";

interface Props {
  lang: Lang;
  sessions: StoredSession[];
  currentSessionId: string;
  onOpen: (session: StoredSession) => void;
  onDelete: (id: string) => void;
  onNew: () => void;
  onClose: () => void;
}

/**
 * Previous conversations stored locally on this device. Opening one
 * restores its bubbles and reconnects to that session id; deleting only
 * removes the local copy.
 */
export const HistoryPanel: React.FC<Props> = ({
  lang,
  sessions,
  currentSessionId,
  onOpen,
  onDelete,
  onNew,
  onClose,
}) => {
  const t = STRINGS[lang];
  const formatDate = (ts: number) => {
    try {
      return new Intl.DateTimeFormat(lang === "ar" ? "ar" : "en", {
        day: "numeric",
        month: "short",
        hour: "2-digit",
        minute: "2-digit",
      }).format(new Date(ts));
    } catch {
      return "";
    }
  };

  return (
    <div className="absolute inset-0 z-40 flex items-stretch justify-start bg-slate-950/50 backdrop-blur-sm">
      <div className="aegis-rise w-full max-w-sm h-full flex flex-col bg-[#0e1626]/97 border-e border-slate-700/60 shadow-2xl">
        <div className="flex items-center justify-between gap-3 px-4 pt-4 pb-3 shrink-0">
          <h2 className="flex items-center gap-2 font-bold text-slate-50 text-[15px]">
            <History className="w-[18px] h-[18px] text-sky-400" />
            {t.history}
          </h2>
          <div className="flex items-center gap-1">
            <button
              onClick={onNew}
              className="flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-sky-500 hover:bg-sky-400 text-slate-950 text-xs font-semibold transition"
            >
              <Plus className="w-3.5 h-3.5" />
              {t.newChat}
            </button>
            <button
              onClick={onClose}
              className="p-1.5 rounded-lg text-slate-400 hover:text-white hover:bg-slate-800 transition"
              title={t.close}
            >
              <X className="w-4 h-4" />
            </button>
          </div>
        </div>
        <p className="px-4 pb-2 text-[11px] text-slate-500 shrink-0">{t.historyHint}</p>

        <div className="flex-1 overflow-y-auto px-3 pb-4 space-y-1.5">
          {sessions.length === 0 && (
            <div className="flex flex-col items-center text-center px-6 py-10 text-slate-400">
              <MessageSquare className="w-8 h-8 text-slate-600 mb-3" />
              <p className="text-[13px] leading-relaxed">{t.historyEmpty}</p>
            </div>
          )}
          {sessions.map((session) => {
            const isCurrent = session.id === currentSessionId;
            return (
              <div
                key={session.id}
                className={`group flex items-start gap-2 px-3 py-2.5 rounded-2xl border transition ${
                  isCurrent
                    ? "bg-sky-500/10 border-sky-500/40"
                    : "bg-slate-900/50 border-slate-800 hover:bg-slate-800/70 hover:border-slate-700"
                }`}
              >
                <button
                  onClick={() => onOpen(session)}
                  className="flex-1 min-w-0 text-start"
                >
                  <span className="flex items-center gap-2">
                    <span dir="auto" className="truncate text-[13px] font-medium text-slate-100">
                      {session.title || t.newChat}
                    </span>
                    {isCurrent && (
                      <span className="shrink-0 text-[10px] px-1.5 py-px rounded-md bg-sky-500/20 text-sky-300 border border-sky-500/30">
                        {t.historyCurrent}
                      </span>
                    )}
                  </span>
                  <span className="block mt-0.5 text-[11px] text-slate-500">
                    {formatDate(session.updatedAt)} · {session.messages.length}{" "}
                    {lang === "ar" ? "رسالة" : "messages"}
                  </span>
                </button>
                <button
                  onClick={() => onDelete(session.id)}
                  className="p-1.5 rounded-lg text-slate-500 hover:text-rose-300 hover:bg-rose-500/15 transition shrink-0"
                  title={t.historyDelete}
                  aria-label={t.historyDelete}
                >
                  <Trash2 className="w-3.5 h-3.5" />
                </button>
              </div>
            );
          })}
        </div>
      </div>
      <button className="flex-1" onClick={onClose} aria-label={t.close} />
    </div>
  );
};

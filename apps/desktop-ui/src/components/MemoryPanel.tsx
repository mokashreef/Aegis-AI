import React, { useCallback, useEffect, useState } from "react";
import { Brain, X, Search, Trash2, Loader2, AlertTriangle, Bot, User } from "lucide-react";
import { Lang, STRINGS } from "../i18n";
import { MemoryItem } from "../types";
import { clearAllMemory, deleteMemoryMessage, searchMemory } from "../services/api";
import { MessageContent } from "./MessageContent";

interface Props {
  lang: Lang;
  onClose: () => void;
}

/**
 * Search / delete what the core remembers, via /api/memory/*.
 * If the core build has no memory service, the panel says so plainly.
 */
export const MemoryPanel: React.FC<Props> = ({ lang, onClose }) => {
  const t = STRINGS[lang];
  const [query, setQuery] = useState("");
  const [results, setResults] = useState<MemoryItem[] | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [confirmClear, setConfirmClear] = useState(false);
  const [busyId, setBusyId] = useState<string | number | null>(null);

  const runSearch = useCallback(
    async (q: string) => {
      setLoading(true);
      setError(null);
      try {
        setResults(await searchMemory(q));
      } catch (err) {
        setResults(null);
        setError(err instanceof Error ? err.message : t.memoryUnavailable);
      } finally {
        setLoading(false);
      }
    },
    [t.memoryUnavailable]
  );

  useEffect(() => {
    runSearch("");
  }, [runSearch]);

  const handleDelete = async (item: MemoryItem) => {
    setBusyId(item.id);
    setNotice(null);
    try {
      await deleteMemoryMessage(item.id);
      setResults((prev) => (prev ? prev.filter((r) => r.id !== item.id) : prev));
      setNotice(t.memoryDeleted);
    } catch (err) {
      setNotice(
        `${t.memoryDeleteFailed}${err instanceof Error ? ` (${err.message})` : ""}`
      );
    } finally {
      setBusyId(null);
    }
  };

  const handleClearAll = async () => {
    setBusyId("all");
    setNotice(null);
    try {
      await clearAllMemory();
      setResults([]);
      setConfirmClear(false);
      setNotice(t.memoryCleared);
    } catch (err) {
      setNotice(
        `${t.memoryDeleteFailed}${err instanceof Error ? ` (${err.message})` : ""}`
      );
    } finally {
      setBusyId(null);
    }
  };

  return (
    <div className="absolute inset-0 z-40 flex items-center justify-center p-4 bg-slate-950/60 backdrop-blur-sm">
      <div className="aegis-rise w-full max-w-lg max-h-full flex flex-col rounded-3xl bg-[#0e1626]/95 border border-slate-700/60 shadow-2xl p-5">
        <div className="flex items-center justify-between gap-3 shrink-0">
          <h2 className="flex items-center gap-2 font-bold text-slate-50 text-[15px]">
            <Brain className="w-5 h-5 text-sky-400" />
            {t.memoryTitle}
          </h2>
          <button
            onClick={onClose}
            className="p-1.5 rounded-lg text-slate-400 hover:text-white hover:bg-slate-800 transition"
            title={t.close}
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <div className="mt-4 flex items-center gap-2 shrink-0">
          <div className="flex-1 flex items-center gap-2 px-3 py-2 rounded-2xl bg-slate-900/70 border border-slate-700/60 focus-within:border-sky-500/60 transition">
            <Search className="w-4 h-4 text-slate-500 shrink-0" />
            <input
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter") runSearch(query.trim());
              }}
              placeholder={t.memorySearchPlaceholder}
              className="flex-1 bg-transparent text-sm text-slate-100 placeholder:text-slate-500 focus:outline-none min-w-0"
            />
          </div>
          <button
            onClick={() => runSearch(query.trim())}
            disabled={loading}
            className="px-4 py-2 rounded-2xl bg-sky-500 hover:bg-sky-400 disabled:opacity-50 text-slate-950 font-semibold text-sm transition"
          >
            {t.memorySearch}
          </button>
        </div>

        {notice && (
          <div className="mt-3 text-[13px] text-sky-200 bg-sky-500/10 border border-sky-500/30 rounded-2xl px-3.5 py-2 shrink-0">
            {notice}
          </div>
        )}

        <div className="mt-3 flex-1 overflow-y-auto min-h-[120px] space-y-2 pe-1">
          {loading && (
            <div className="flex items-center gap-2 text-sm text-slate-300 py-4">
              <Loader2 className="w-4 h-4 animate-spin text-sky-400" />
              {t.memoryLoading}
            </div>
          )}
          {!loading && error && (
            <div className="flex items-start gap-2 text-[13px] leading-relaxed text-amber-200 bg-amber-500/10 border border-amber-500/30 rounded-2xl px-3.5 py-3">
              <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5" />
              <span>
                {t.memoryUnavailable}
                <span dir="ltr" className="block text-[11px] text-amber-300/70 mt-1 font-mono">
                  {error}
                </span>
              </span>
            </div>
          )}
          {!loading && !error && results && results.length === 0 && (
            <p className="text-sm text-slate-400 py-4 text-center leading-relaxed">
              {t.memoryEmpty}
            </p>
          )}
          {!loading &&
            results?.map((item) => (
              <div
                key={String(item.id)}
                className="flex items-start gap-2.5 px-3.5 py-3 rounded-2xl bg-slate-900/60 border border-slate-800"
              >
                <div
                  className={`w-7 h-7 rounded-lg flex items-center justify-center shrink-0 ${
                    item.role === "user"
                      ? "bg-slate-700 text-slate-200"
                      : "bg-sky-500/20 text-sky-400"
                  }`}
                  title={item.role === "user" ? t.roleUser : t.roleAssistant}
                >
                  {item.role === "user" ? <User className="w-4 h-4" /> : <Bot className="w-4 h-4" />}
                </div>
                <div className="flex-1 min-w-0 text-[13px] text-slate-200">
                  <MessageContent content={item.content} />
                  {item.created_at && (
                    <div dir="ltr" className="text-[11px] text-slate-500 font-mono mt-1 text-start">
                      {item.created_at}
                    </div>
                  )}
                </div>
                <button
                  onClick={() => handleDelete(item)}
                  disabled={busyId === item.id}
                  className="p-1.5 rounded-lg text-slate-500 hover:text-rose-400 hover:bg-rose-500/10 transition shrink-0 disabled:opacity-50"
                  title={t.memoryDelete}
                >
                  {busyId === item.id ? (
                    <Loader2 className="w-4 h-4 animate-spin" />
                  ) : (
                    <Trash2 className="w-4 h-4" />
                  )}
                </button>
              </div>
            ))}
        </div>

        <div className="mt-4 pt-3 border-t border-slate-800 shrink-0">
          {!confirmClear ? (
            <button
              onClick={() => setConfirmClear(true)}
              className="flex items-center gap-2 px-3.5 py-2 rounded-2xl bg-rose-500/10 hover:bg-rose-500/20 border border-rose-500/30 text-rose-300 text-sm font-medium transition"
            >
              <Trash2 className="w-4 h-4" />
              {t.memoryClearAll}
            </button>
          ) : (
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-[13px] text-rose-200 flex-1 min-w-[180px]">
                {t.memoryClearConfirm}
              </span>
              <button
                onClick={handleClearAll}
                disabled={busyId === "all"}
                className="px-3.5 py-2 rounded-2xl bg-rose-500 hover:bg-rose-400 disabled:opacity-50 text-white text-sm font-semibold transition"
              >
                {busyId === "all" ? <Loader2 className="w-4 h-4 animate-spin" /> : t.memoryClearYes}
              </button>
              <button
                onClick={() => setConfirmClear(false)}
                className="px-3.5 py-2 rounded-2xl bg-slate-800 hover:bg-slate-700 text-slate-200 text-sm transition"
              >
                {t.confirmCancel}
              </button>
            </div>
          )}
        </div>
      </div>
    </div>
  );
};

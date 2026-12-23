import React from "react";

/** True when the text is predominantly Arabic, so it renders RTL. */
export function isArabicText(text: string): boolean {
  const arabic = (text.match(/[\u0600-\u06FF]/g) || []).length;
  const latin = (text.match(/[A-Za-z]/g) || []).length;
  return arabic > 0 && arabic >= latin;
}

function renderInline(text: string, keyPrefix: string): React.ReactNode[] {
  const parts = text.split(/(\*\*[^*]+\*\*|`[^`]+`)/g).filter(Boolean);
  return parts.map((part, i) => {
    const key = `${keyPrefix}-${i}`;
    if (part.startsWith("**") && part.endsWith("**")) {
      return <strong key={key}>{part.slice(2, -2)}</strong>;
    }
    if (part.startsWith("`") && part.endsWith("`")) {
      return (
        <code key={key} dir="ltr" className="font-mono text-[0.92em] bg-slate-900/60 px-1 rounded">
          {part.slice(1, -1)}
        </code>
      );
    }
    return <span key={key}>{part}</span>;
  });
}

/**
 * Minimal, safe markdown-lite renderer: headings, bold, inline code and
 * bullet/numbered lists. Raw model output must never show literal ### or **
 * to the user, and Arabic replies must flow right-to-left.
 */
export function MessageContent({ content }: { content: string }) {
  const rtl = isArabicText(content);
  const lines = content.split("\n");
  const blocks: React.ReactNode[] = [];
  let list: string[] = [];

  const flushList = (key: string) => {
    if (!list.length) return;
    const items = list;
    list = [];
    blocks.push(
      <ul key={key} className="list-disc ps-5 space-y-1 my-1">
        {items.map((item, i) => (
          <li key={i}>{renderInline(item, `${key}-${i}`)}</li>
        ))}
      </ul>
    );
  };

  lines.forEach((rawLine, idx) => {
    const line = rawLine.trimEnd();
    const key = `l${idx}`;
    const heading = line.match(/^#{1,6}\s+(.*)$/);
    const bullet = line.match(/^\s*[-*•]\s+(.*)$/);
    const numbered = line.match(/^\s*\d+[.)]\s+(.*)$/);
    if (bullet || numbered) {
      list.push((bullet || numbered)![1]);
      return;
    }
    flushList(key);
    if (!line.trim()) return;
    if (heading) {
      blocks.push(
        <div key={key} className="font-semibold mt-2 mb-1">
          {renderInline(heading[1], key)}
        </div>
      );
    } else {
      blocks.push(
        <p key={key} className="my-1 whitespace-pre-wrap">
          {renderInline(line, key)}
        </p>
      );
    }
  });
  flushList("end");

  return (
    <div dir={rtl ? "rtl" : "ltr"} className={rtl ? "text-right" : "text-left"}>
      {blocks.length ? blocks : content}
    </div>
  );
}

import React from "react";

/** True when the text is predominantly Arabic, so it renders RTL. */
export function isArabicText(text: string): boolean {
  const arabic = (text.match(/[\u0600-\u06FF]/g) || []).length;
  const latin = (text.match(/[A-Za-z]/g) || []).length;
  return arabic > 0 && arabic >= latin;
}

const SAFE_HREF = /^(https?:\/\/|mailto:)/i;

/**
 * Inline formatting: **bold**, *italic*, `code`, ~~strike~~,
 * [label](url) and bare URLs. Everything else stays literal text, so model
 * output can never inject markup — and raw ** / ## never reach the user.
 */
function renderInline(text: string, keyPrefix: string): React.ReactNode[] {
  const pattern =
    /(\*\*[^*]+\*\*|__[^_]+__|\*[^*\n]+\*|`[^`]+`|~~[^~]+~~|\[[^\]]+\]\([^)\s]+\)|https?:\/\/[^\s<>()[\]]+)/g;
  const parts = text.split(pattern).filter((p) => p !== undefined && p !== "");
  return parts.map((part, i) => {
    const key = `${keyPrefix}-${i}`;
    if ((part.startsWith("**") && part.endsWith("**")) || (part.startsWith("__") && part.endsWith("__"))) {
      return (
        <strong key={key} className="font-semibold text-slate-50">
          {renderInline(part.slice(2, -2), key)}
        </strong>
      );
    }
    if (part.startsWith("*") && part.endsWith("*") && part.length > 2) {
      return <em key={key}>{part.slice(1, -1)}</em>;
    }
    if (part.startsWith("~~") && part.endsWith("~~")) {
      return <s key={key}>{part.slice(2, -2)}</s>;
    }
    if (part.startsWith("`") && part.endsWith("`")) {
      return (
        <code
          key={key}
          dir="ltr"
          className="font-mono text-[0.9em] bg-slate-950/60 text-sky-200 px-1.5 py-0.5 rounded-md border border-slate-700/50 break-all"
        >
          {part.slice(1, -1)}
        </code>
      );
    }
    const link = part.match(/^\[([^\]]+)\]\(([^)\s]+)\)$/);
    if (link) {
      if (SAFE_HREF.test(link[2])) {
        return (
          <a
            key={key}
            href={link[2]}
            target="_blank"
            rel="noreferrer noopener"
            className="text-sky-300 underline decoration-sky-500/50 underline-offset-2 hover:text-sky-200 break-all"
          >
            {link[1]}
          </a>
        );
      }
      return <span key={key}>{link[1]}</span>;
    }
    if (/^https?:\/\//.test(part)) {
      const href = part.replace(/[.,;:!?؟،]+$/, "");
      const tail = part.slice(href.length);
      return (
        <span key={key}>
          <a
            href={href}
            target="_blank"
            rel="noreferrer noopener"
            dir="ltr"
            className="text-sky-300 underline decoration-sky-500/50 underline-offset-2 hover:text-sky-200 break-all"
          >
            {href}
          </a>
          {tail}
        </span>
      );
    }
    return <span key={key}>{part}</span>;
  });
}

function splitTableRow(line: string): string[] {
  return line
    .trim()
    .replace(/^\|/, "")
    .replace(/\|$/, "")
    .split("|")
    .map((c) => c.trim());
}

const isTableSeparator = (line: string) =>
  /^\s*\|?[\s:|-]+\|?\s*$/.test(line) && line.includes("-") && line.includes("|");

/**
 * Safe markdown-lite renderer: headings, bold/italic, inline + fenced code,
 * bullet/numbered lists, blockquotes, tables, links and rules.
 * No truncation — long replies render in full, Arabic flows RTL.
 */
export function MessageContent({ content }: { content: string }) {
  const rtl = isArabicText(content);
  const lines = content.split("\n");
  const blocks: React.ReactNode[] = [];
  let list: { ordered: boolean; items: string[] } | null = null;
  let code: { lang: string; lines: string[] } | null = null;
  let table: string[][] | null = null;

  const flushList = (key: string) => {
    if (!list) return;
    const { ordered, items } = list;
    list = null;
    const Tag = ordered ? "ol" : "ul";
    blocks.push(
      <Tag
        key={key}
        className={`${ordered ? "list-decimal" : "list-disc"} ps-5 space-y-1 my-1.5 marker:text-sky-400`}
      >
        {items.map((item, i) => (
          <li key={i} className="leading-relaxed">
            {renderInline(item, `${key}-${i}`)}
          </li>
        ))}
      </Tag>
    );
  };

  const flushCode = (key: string) => {
    if (!code) return;
    const { lang, lines: codeLines } = code;
    code = null;
    blocks.push(
      <div key={key} className="my-2 rounded-xl overflow-hidden border border-slate-700/60 bg-slate-950/70">
        {lang && (
          <div dir="ltr" className="px-3 py-1 text-[10px] font-mono uppercase tracking-wider text-slate-400 bg-slate-900/80 border-b border-slate-800 text-left">
            {lang}
          </div>
        )}
        <pre dir="ltr" className="px-3 py-2.5 overflow-x-auto text-left">
          <code className="font-mono text-[12.5px] leading-relaxed text-slate-100 whitespace-pre">
            {codeLines.join("\n")}
          </code>
        </pre>
      </div>
    );
  };

  const flushTable = (key: string) => {
    if (!table || table.length === 0) {
      table = null;
      return;
    }
    const [head, ...rows] = table;
    table = null;
    blocks.push(
      <div key={key} className="my-2 overflow-x-auto rounded-xl border border-slate-700/60">
        <table className="w-full text-[13px] border-collapse">
          <thead>
            <tr className="bg-slate-900/70">
              {head.map((cell, i) => (
                <th key={i} className="px-3 py-1.5 text-start font-semibold border-b border-slate-700/60">
                  {renderInline(cell, `${key}-h${i}`)}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map((row, r) => (
              <tr key={r} className={r % 2 ? "bg-slate-900/40" : ""}>
                {row.map((cell, i) => (
                  <td key={i} className="px-3 py-1.5 border-b border-slate-800/60 align-top">
                    {renderInline(cell, `${key}-${r}-${i}`)}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    );
  };

  lines.forEach((rawLine, idx) => {
    const line = rawLine.replace(/\s+$/, "");
    const key = `l${idx}`;

    const fence = line.match(/^\s*```(\w*)\s*$/);
    if (fence) {
      if (code) flushCode(key);
      else {
        flushList(key);
        flushTable(key);
        code = { lang: fence[1], lines: [] };
      }
      return;
    }
    if (code) {
      code.lines.push(rawLine);
      return;
    }

    if (line.includes("|") && idx + 1 < lines.length && isTableSeparator(lines[idx + 1])) {
      flushList(key);
      table = [splitTableRow(line)];
      return;
    }
    if (table) {
      if (isTableSeparator(line)) return;
      if (line.includes("|") && line.trim()) {
        table.push(splitTableRow(line));
        return;
      }
      flushTable(key);
      // fall through to render this line normally
    }

    const heading = line.match(/^(#{1,6})\s+(.*)$/);
    const bullet = line.match(/^\s*[-*•]\s+(.*)$/);
    const numbered = line.match(/^\s*\d+[.)]\s+(.*)$/);
    const quote = line.match(/^\s*>\s?(.*)$/);

    if (bullet || numbered) {
      const ordered = Boolean(numbered);
      if (!list || list.ordered !== ordered) {
        flushList(key);
        list = { ordered, items: [] };
      }
      list.items.push((bullet || numbered)![1]);
      return;
    }
    flushList(key);

    if (!line.trim()) return;
    if (/^\s*(-{3,}|\*{3,}|_{3,})\s*$/.test(line)) {
      blocks.push(<hr key={key} className="my-3 border-slate-700/60" />);
    } else if (heading) {
      const level = heading[1].length;
      blocks.push(
        <div
          key={key}
          className={`font-semibold text-slate-50 mt-3 mb-1 first:mt-0 ${
            level <= 2 ? "text-[15px]" : "text-sm"
          }`}
        >
          {renderInline(heading[2], key)}
        </div>
      );
    } else if (quote) {
      blocks.push(
        <blockquote
          key={key}
          className="my-1.5 ps-3 border-s-2 border-sky-500/60 text-slate-300"
        >
          {renderInline(quote[1], key)}
        </blockquote>
      );
    } else {
      blocks.push(
        <p key={key} className="my-1 leading-relaxed whitespace-pre-wrap break-words">
          {renderInline(line, key)}
        </p>
      );
    }
  });
  flushList("end-list");
  flushCode("end-code");
  flushTable("end-table");

  return (
    <div dir={rtl ? "rtl" : "ltr"} className={rtl ? "text-right" : "text-left"}>
      {blocks.length ? blocks : content}
    </div>
  );
}

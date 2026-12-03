"use client";

import { useMemo, useState } from "react";
import { Bug, ChevronDown, X } from "lucide-react";
import type { SearchResponse, FreshArticle, SourceResult } from "@/lib/api/types";
import { useI18n } from "@/lib/i18n/LocaleProvider";
import { scoreArticle, type MatchedIn } from "@/lib/analysis/relevance";

const STATUS_COLORS: Record<string, string> = {
  success: "text-teal-300",
  partial: "text-amber-300",
  failed: "text-rose-300",
  skipped: "text-slate-400",
};

function statusClass(status: string): string {
  return STATUS_COLORS[status] ?? "text-slate-300";
}

function matchedLabel(
  matchedIn: MatchedIn,
  messages: ReturnType<typeof useI18n>["messages"],
): string {
  if (matchedIn === "title") return messages.matchedTitle;
  if (matchedIn === "excerpt") return messages.matchedExcerpt;
  if (matchedIn === "content") return messages.matchedContent;
  return messages.matchedNone;
}

function SourceTable({
  rows,
  messages,
}: {
  rows: SourceResult[];
  messages: ReturnType<typeof useI18n>["messages"];
}) {
  if (rows.length === 0) {
    return <p className="mt-2 text-[0.7rem] text-slate-500">{messages.debugNoData}</p>;
  }

  return (
    <div className="mt-2 overflow-x-auto">
      <table className="w-full border-collapse text-[0.66rem]">
        <thead>
          <tr className="text-start text-slate-500">
            <th className="px-1.5 py-1 text-start font-semibold">{messages.debugSource}</th>
            <th className="px-1.5 py-1 text-start font-semibold">{messages.debugStatus}</th>
            <th className="px-1.5 py-1 text-start font-semibold">{messages.debugRetrieved}</th>
            <th className="px-1.5 py-1 text-start font-semibold">{messages.debugStored}</th>
            <th className="px-1.5 py-1 text-start font-semibold">{messages.debugDuplicates}</th>
            <th className="px-1.5 py-1 text-start font-semibold">{messages.debugErrors}</th>
            <th className="px-1.5 py-1 text-start font-semibold">{messages.debugDuration}</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={`${row.source_type}-${row.source}`} className="border-t border-white/5">
              <td className="px-1.5 py-1.5">
                <div className="font-semibold text-slate-200">{row.source}</div>
                <div className="text-[0.6rem] uppercase tracking-wide text-slate-500">
                  {row.source_type}
                </div>
              </td>
              <td className={`px-1.5 py-1.5 font-bold ${statusClass(row.status)}`}>
                {row.status}
              </td>
              <td className="px-1.5 py-1.5 text-slate-300">{row.retrieved}</td>
              <td className="px-1.5 py-1.5 text-slate-300">{row.stored}</td>
              <td className="px-1.5 py-1.5 text-slate-300">{row.duplicates}</td>
              <td className="max-w-[180px] px-1.5 py-1.5 text-rose-200/80">
                <span className="block truncate" title={row.errors.join("; ")}>
                  {row.errors.length ? row.errors.join("; ") : "—"}
                </span>
              </td>
              <td className="px-1.5 py-1.5 text-slate-300">
                {row.duration_seconds.toFixed(1)}s
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function DebugPanel({
  summary,
  articleCount,
  articles,
  keywords,
}: {
  summary: SearchResponse | null;
  articleCount: number;
  articles: FreshArticle[];
  keywords: string[];
}) {
  const { messages } = useI18n();
  const [open, setOpen] = useState(false);

  const topResults = useMemo(
    () =>
      articles
        .map((article) => ({ article, ...scoreArticle(article, keywords) }))
        .sort((left, right) => right.score - left.score)
        .slice(0, 8),
    [articles, keywords],
  );

  if (!open) {
    return (
      <button
        type="button"
        onClick={() => setOpen(true)}
        className="fixed bottom-4 start-4 z-40 inline-flex h-8 items-center gap-1.5 rounded-full bg-slate-900 px-3 text-[0.68rem] font-bold text-white shadow-lg"
      >
        <Bug size={12} />
        {messages.debugOpen}
      </button>
    );
  }

  return (
    <div className="fixed inset-x-3 bottom-3 z-[70] max-h-[80vh] overflow-auto rounded-3xl bg-slate-950 p-4 text-slate-200 shadow-2xl sm:inset-x-auto sm:start-4 sm:w-[560px]">
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-2 text-sm font-bold">
          <Bug size={15} className="text-teal-300" />
          {messages.debugTitle}
        </div>
        <button
          type="button"
          onClick={() => setOpen(false)}
          className="rounded-full p-1.5 text-slate-400 hover:bg-white/10"
          aria-label={messages.debugClose}
        >
          <X size={15} />
        </button>
      </div>

      <div className="mt-4 grid grid-cols-2 gap-2 text-[0.72rem]">
        <div className="rounded-xl bg-white/5 p-3">
          <div className="text-slate-500">{messages.debugStatus}</div>
          <div className="mt-1 font-bold text-teal-200">{summary?.status ?? "idle"}</div>
        </div>
        <div className="rounded-xl bg-white/5 p-3">
          <div className="text-slate-500">{messages.debugFresh}</div>
          <div className="mt-1 font-bold text-teal-200">{articleCount}</div>
        </div>
      </div>

      <div className="mt-4 text-[0.7rem] font-bold text-slate-400">
        {messages.debugSources}
      </div>
      {summary ? <div className="mt-3 rounded-xl bg-white/5 p-3 text-[0.68rem] leading-6 text-slate-400"><div>Qwen: {summary.expansion.status}{summary.expansion.cached ? " (cached)" : ""}</div><div>Search cache: {summary.discovery_cache_hit ? "hit" : "miss / partial"}</div><div dir="auto">Queries: {summary.queries_used.join(" · ")}</div><div>Enrichment: {JSON.stringify(summary.enrichment_counts)}</div></div> : null}
      <SourceTable rows={summary?.source_results ?? []} messages={messages} />

      <div className="mt-4 text-[0.7rem] font-bold text-slate-400">
        {messages.debugVisible}
      </div>
      {topResults.length === 0 ? (
        <p className="mt-2 text-[0.7rem] text-slate-500">{messages.debugNoData}</p>
      ) : (
        <div className="mt-2 overflow-x-auto">
          <table className="w-full border-collapse text-[0.66rem]">
            <thead>
              <tr className="text-slate-500">
                <th className="px-1.5 py-1 text-start font-semibold">
                  {messages.debugArticle}
                </th>
                <th className="px-1.5 py-1 text-start font-semibold">
                  {messages.debugMatched}
                </th>
                <th className="px-1.5 py-1 text-start font-semibold">
                  {messages.debugScore}
                </th>
              </tr>
            </thead>
            <tbody>
              {topResults.map(({ article, score, matchedIn }) => (
                <tr key={`${article.canonical_url}-${article.content_hash}`} className="border-t border-white/5">
                  <td className="max-w-[300px] px-1.5 py-1.5">
                    <span className="block truncate text-slate-200" title={article.title}>
                      {article.title}
                    </span>
                    <span className="text-[0.6rem] text-slate-500">{article.source_name}</span>
                  </td>
                  <td className="px-1.5 py-1.5 text-slate-300">
                    {matchedLabel(matchedIn, messages)}
                  </td>
                  <td className="px-1.5 py-1.5 font-bold text-teal-200">{score}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      <details className="mt-4">
        <summary className="flex cursor-pointer items-center gap-2 text-xs font-bold text-slate-400">
          <ChevronDown size={13} />
          {messages.debugSummary}
        </summary>
        <pre className="mt-3 overflow-auto rounded-2xl bg-black/30 p-3 text-[0.64rem] leading-5 text-slate-300">
          {summary ? JSON.stringify(summary, null, 2) : "No collection yet"}
        </pre>
      </details>
    </div>
  );
}

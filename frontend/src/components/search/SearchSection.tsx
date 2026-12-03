"use client";

import { useState, type FormEvent } from "react";
import { Plus, Search, Sparkles, Wand2, X } from "lucide-react";
import { useI18n } from "@/lib/i18n/LocaleProvider";
import { SectionHeading } from "@/components/ui/SectionHeading";
import type { MatchMode } from "@/lib/api/types";

interface SearchSectionProps {
  intent: string;
  onIntentChange: (value: string) => void;
  keywords: string[];
  related: string[];
  matchMode: MatchMode;
  onMatchModeChange: (mode: MatchMode) => void;
  expandQuery: boolean;
  onExpandQueryChange: (enabled: boolean) => void;
  lastWeek: boolean;
  onLastWeekChange: (enabled: boolean) => void;
  onAddKeyword: (value: string) => void;
  onRemoveKeyword: (value: string) => void;
  onSuggest: () => void;
  onSubmit: () => void;
}

export function SearchSection({
  intent,
  onIntentChange,
  keywords,
  related,
  matchMode,
  onMatchModeChange,
  expandQuery,
  onExpandQueryChange,
  lastWeek,
  onLastWeekChange,
  onAddKeyword,
  onRemoveKeyword,
  onSuggest,
  onSubmit,
}: SearchSectionProps) {
  const { messages } = useI18n();
  const [draft, setDraft] = useState("");

  const addDraft = (event: FormEvent) => {
    event.preventDefault();
    const value = draft.trim();
    if (!value) {
      return;
    }
    onAddKeyword(value);
    setDraft("");
  };

  return (
    <section id="search" className="relative px-4 py-14 sm:px-6 sm:py-20">
      <div className="mx-auto max-w-5xl">
        <SectionHeading index="01" title={messages.searchTitle} subtitle={messages.searchSubtitle} />

        <div className="card mt-8 p-4 sm:p-7">
          <label
            htmlFor="topic-input"
            className="mb-2 block text-[0.72rem] font-bold uppercase tracking-[0.18em] text-slate-400"
          >
            {messages.searchTitle}
          </label>
          <div className="pill-input flex h-16 items-center gap-3 px-4 sm:h-[4.5rem] sm:px-5">
            <Search size={21} style={{ color: "var(--teal)" }} className="shrink-0" />
            <input
              id="topic-input"
              type="text"
              value={intent}
              onChange={(event) => onIntentChange(event.target.value)}
              onKeyDown={(event) => {
                if (event.key === "Enter") {
                  event.preventDefault();
                  onSubmit();
                }
              }}
              placeholder={messages.searchPlaceholder}
              className="h-full w-full bg-transparent text-base font-semibold text-[color:var(--navy)] outline-none placeholder:font-normal placeholder:text-slate-400 sm:text-lg"
              dir="auto"
              autoComplete="off"
              maxLength={200}
              aria-label={messages.searchTitle}
            />
            {intent ? (
              <button
                type="button"
                onClick={() => onIntentChange("")}
                aria-label={messages.clearFilters}
                className="tap inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-slate-100 text-slate-500 hover:bg-slate-200"
              >
                <X size={15} />
              </button>
            ) : null}
          </div>

          <div className="mt-4 flex flex-wrap items-center gap-3">
            <div className="segmented" role="group" aria-label={messages.matchMode}>
              <button type="button" data-active={matchMode === "topic"} aria-pressed={matchMode === "topic"} onClick={() => onMatchModeChange("topic")}>{messages.matchTopic}</button>
              <button type="button" data-active={matchMode === "phrase"} aria-pressed={matchMode === "phrase"} onClick={() => onMatchModeChange("phrase")}>{messages.matchPhrase}</button>
            </div>
            <p className="text-[0.74rem] text-slate-400">{matchMode === "topic" ? messages.matchTopicHint : messages.matchPhraseHint}</p>
          </div>

          <div id="keywords" className="mt-6 scroll-mt-32">
            <label className="mb-4 flex cursor-pointer items-start gap-2 text-[0.78rem] text-[color:var(--muted)]">
              <input type="checkbox" checked={lastWeek} onChange={(event) => onLastWeekChange(event.target.checked)} className="mt-0.5 accent-teal-600" />
              <span><span className="font-bold text-[color:var(--navy)]">{messages.lastWeek}</span><span className="mt-1 block text-[0.72rem]">{messages.lastWeekHint}</span></span>
            </label>
            <label className="mb-4 flex cursor-pointer items-start gap-2 text-[0.78rem] text-[color:var(--muted)]">
              <input type="checkbox" checked={expandQuery && matchMode === "topic"} disabled={matchMode === "phrase"} onChange={(event) => onExpandQueryChange(event.target.checked)} className="mt-0.5 accent-teal-600" />
              <span><span className="font-bold text-[color:var(--navy)]">{messages.expandQueryLabel}</span><span className="mt-1 block text-[0.72rem]">{messages.expandQueryHint}</span></span>
            </label>
            <div className="mb-2.5 flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <Sparkles size={15} style={{ color: "var(--teal)" }} />
                <span className="text-[0.78rem] font-bold text-[color:var(--navy)]">
                  {messages.keywordsLabel}
                </span>
                <span className="hidden text-[0.74rem] text-[color:var(--muted)] sm:inline">
                  {messages.keywordsHint}
                </span>
              </div>
              <button
                type="button"
                onClick={onSuggest}
                className="tap inline-flex items-center gap-1.5 rounded-full border border-[color:var(--line)] bg-white px-2.5 py-1 text-[0.72rem] font-semibold text-[color:var(--muted)] hover:text-[color:var(--navy)]"
              >
                <Wand2 size={12} />
                {messages.suggestAgain}
              </button>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              {keywords.length === 0 ? (
                <span className="text-[0.8rem] text-slate-400">{messages.keywordsEmpty}</span>
              ) : (
                keywords.map((keyword, index) => (
                  <span
                    key={`${keyword}-${index}`}
                    className="chip animate-fade-in gap-1.5 border-[color:var(--teal)]/30 py-1.5 ps-3 pe-1.5 text-[color:var(--navy)]"
                    style={{ background: "rgba(228, 247, 245, 0.8)" }}
                  >
                    {keyword}
                    <button
                      type="button"
                      onClick={() => onRemoveKeyword(keyword)}
                      className="inline-flex h-5 w-5 items-center justify-center rounded-full text-teal-700/70 hover:bg-white"
                      aria-label={`${messages.clearFilters}: ${keyword}`}
                    >
                      <X size={12} />
                    </button>
                  </span>
                ))
              )}
            </div>

            {related.length > 0 ? (
              <div className="mt-2.5 flex flex-wrap items-center gap-1.5">
                <span className="text-[0.7rem] font-bold text-slate-400">
                  {messages.relatedPhrases}
                </span>
                {related.map((term) => (
                  <button
                    key={term}
                    type="button"
                    onClick={() => onAddKeyword(term)}
                    className="chip inline-flex items-center gap-1 border-dashed border-[color:var(--teal)]/40 bg-white py-1 text-[0.72rem] text-[color:var(--teal-dark)] hover:bg-[color:var(--teal-soft)]"
                    aria-label={`${messages.addKeyword}: ${term}`}
                  >
                    <Plus size={11} />
                    {term}
                  </button>
                ))}
              </div>
            ) : null}

            <form onSubmit={addDraft} className="mt-3 flex items-center gap-2">
              <div className="pill-input flex h-9 items-center gap-2 px-3">
                <Plus size={14} style={{ color: "var(--muted)" }} />
                <input
                  value={draft}
                  onChange={(event) => setDraft(event.target.value)}
                  placeholder={messages.keywordPlaceholder}
                  maxLength={200}
                  dir="auto"
                  className="w-40 bg-transparent text-[0.8rem] outline-none placeholder:text-slate-400 sm:w-56"
                  aria-label={messages.keywordPlaceholder}
                />
              </div>
              <button
                type="submit"
                disabled={!draft.trim()}
                className="btn-ghost h-9 px-3.5 text-[0.76rem] disabled:cursor-not-allowed disabled:opacity-40"
              >
                {messages.addKeyword}
              </button>
            </form>
          </div>

          <div className="mt-6 flex items-center justify-between gap-3 border-t border-[color:var(--line)] pt-4">
            <p className="hidden text-[0.74rem] text-slate-400 sm:block">
              {messages.keywordsHint}
            </p>
            <button
              type="button"
              onClick={() => document.getElementById("sources")?.scrollIntoView({ behavior: "smooth" })}
              className="btn-ghost h-9 px-4 text-[0.78rem]"
            >
              {messages.navSources}
            </button>
          </div>
        </div>

        <div className="sr-only" aria-live="polite">
          {keywords.length ? keywords.join(", ") : ""}
        </div>
      </div>
    </section>
  );
}

"use client";

import { useEffect, useMemo, useState } from "react";
import { Layers3, Search, X } from "lucide-react";
import type { FreshArticle, SourceType } from "@/lib/api/types";
import { SectionHeading } from "@/components/ui/SectionHeading";
import { ArticleCard } from "./ArticleCard";
import { useI18n } from "@/lib/i18n/LocaleProvider";
import { formatMessage } from "@/lib/i18n/dictionary";
import { SOURCE_TYPE_ORDER } from "@/lib/sources";
import { languageKey, normalizeForMatch } from "@/lib/text/arabic";
import { articleKey, scoreArticle } from "@/lib/analysis/relevance";

type Phase = "idle" | "loading" | "ready" | "error";
type SortMode = "relevance" | "newest" | "oldest";

function sourceLabel(type: SourceType, messages: ReturnType<typeof useI18n>["messages"]): string {
  return type === "web_search" ? messages.sourceWebSearch : type === "rss" ? messages.sourceRss : messages.sourceWebsite;
}

function languageLabel(value: string, messages: ReturnType<typeof useI18n>["messages"]): string {
  return value === "ar" ? messages.languageAr : value === "en" ? messages.languageEn : messages.languageOther;
}

function SkeletonCard() {
  return (
    <div className="card h-[286px] p-5">
      <div className="flex gap-3"><div className="skeleton h-10 w-10 squircle" /><div className="flex-1"><div className="skeleton h-3 w-32 rounded-full" /><div className="skeleton mt-2 h-3 w-20 rounded-full" /></div></div>
      <div className="skeleton mt-5 h-5 w-full rounded-full" />
      <div className="skeleton mt-3 h-4 w-5/6 rounded-full" />
      <div className="skeleton mt-5 h-3 w-full rounded-full" />
      <div className="skeleton mt-2 h-3 w-2/3 rounded-full" />
    </div>
  );
}

function EmptyResults({ title, body }: { title: string; body: string }) {
  return (
    <div className="card flex flex-col items-center justify-center px-6 py-16 text-center">
      <span className="squircle inline-flex h-14 w-14 items-center justify-center" style={{ background: "var(--teal-soft)", color: "var(--teal)" }}>
        <Search size={24} />
      </span>
      <h3 className="mt-5 text-lg font-extrabold text-[color:var(--navy)]">{title}</h3>
      <p className="mt-2 max-w-sm text-sm leading-6 text-[color:var(--muted)]">{body}</p>
    </div>
  );
}

export function ExplorerSection({ phase, articles, query, keywords, notice, emptyTitle, relatedQueries = [], visionBusyKey, visionDisabled, onAnalyzeImage, onOpenAnalysis }: { phase: Phase; articles: FreshArticle[]; query: string; keywords: string[]; notice?: string | null; emptyTitle?: string; relatedQueries?: string[]; visionBusyKey?: string | null; visionDisabled?: boolean; onAnalyzeImage?: (key: string) => void; onOpenAnalysis?: (article: FreshArticle) => void }) {
  const { locale, messages } = useI18n();
  const [text, setText] = useState("");
  const [sourceFilter, setSourceFilter] = useState<SourceType | "all">("all");
  const [languageFilter, setLanguageFilter] = useState("all");
  const [sort, setSort] = useState<SortMode>("relevance");
  const [grouped, setGrouped] = useState(false);
  const [publishers, setPublishers] = useState<string[]>([]);
  const resultIdentity = articles.map(a => a.canonical_url || a.source_url).join("|");

  useEffect(() => {
    setText("");
    setSourceFilter("all");
    setLanguageFilter("all");
    setSort("relevance");
    setGrouped(false);
    setPublishers([]);
  }, [resultIdentity, query]);

  const publisherOptions = useMemo(() => {
    const options = new Map<string, { key: string; label: string; count: number }>();
    for (const article of articles) {
      const label = article.source_name.trim();
      const key = label.toLowerCase();
      const entry = options.get(key);
      if (entry) entry.count += 1;
      else options.set(key, { key, label, count: 1 });
    }
    return [...options.values()].sort((a, b) => b.count - a.count || a.label.localeCompare(b.label, locale));
  }, [articles, locale]);

  const togglePublisher = (key: string) => setPublishers(current =>
    current.includes(key) ? current.filter(value => value !== key) : [...current, key]);

  const sourceOptions = useMemo(
    () => SOURCE_TYPE_ORDER.filter((type) => articles.some((article) => article.source_type === type)),
    [articles],
  );
  const languageOptions = useMemo(
    () => [...new Set(articles.map((article) => languageKey(article.language)))].sort(),
    [articles],
  );
  const relevanceScores = useMemo(() => {
    const scores = new Map<string, number>();
    for (const article of articles) {
      scores.set(articleKey(article), scoreArticle(article, keywords).score);
    }
    return scores;
  }, [articles, keywords]);

  const filtered = useMemo(() => {
    const needle = normalizeForMatch(text);
    return [...articles]
      .filter((article) => {
        if (sourceFilter !== "all" && article.source_type !== sourceFilter) return false;
        if (languageFilter !== "all" && languageKey(article.language) !== languageFilter) return false;
        if (publishers.length && !publishers.includes(article.source_name.trim().toLowerCase())) return false;
        if (!needle) return true;
        return normalizeForMatch([article.title, article.excerpt, article.content, article.source_name].join(" ")).includes(needle);
      })
      .sort((left, right) => {
        if (sort === "relevance") {
          const diff = (relevanceScores.get(articleKey(right)) ?? 0) - (relevanceScores.get(articleKey(left)) ?? 0);
          if (diff !== 0) return diff;
        }
        const leftTime = left.published_at ? Date.parse(left.published_at) : Number.NaN;
        const rightTime = right.published_at ? Date.parse(right.published_at) : Number.NaN;
        if (Number.isNaN(leftTime) && Number.isNaN(rightTime)) return 0;
        if (Number.isNaN(leftTime)) return 1;
        if (Number.isNaN(rightTime)) return -1;
        return sort === "oldest" ? leftTime - rightTime : rightTime - leftTime;
      });
  }, [articles, languageFilter, publishers, relevanceScores, sort, sourceFilter, text]);

  const groups = useMemo(
    () => SOURCE_TYPE_ORDER.map((type) => ({ type, items: filtered.filter((article) => article.source_type === type) })).filter((group) => group.items.length),
    [filtered],
  );
  const hasFilters = Boolean(text || publishers.length || sourceFilter !== "all" || languageFilter !== "all" || sort !== "relevance" || grouped);

  const clearFilters = () => {
    setText("");
    setSourceFilter("all");
    setLanguageFilter("all");
    setSort("relevance");
    setGrouped(false);
    setPublishers([]);
  };

  const subtitle = query ? formatMessage(messages.resultsFor, { q: query }) : messages.resultsSubtitle;

  return (
    <section id="results" className="relative px-4 py-14 sm:px-6 sm:py-20">
      <div className="mx-auto max-w-6xl">
        <SectionHeading
          index="03"
          title={messages.resultsTitle}
          subtitle={subtitle}
          aside={phase === "ready" ? <span className="chip border-[color:var(--teal)]/30" style={{ background: "var(--teal-soft)" }}>{formatMessage(messages.resultsCount, { n: articles.length })}</span> : undefined}
        />

        <div className="mt-7">
          {phase === "ready" && relatedQueries.length ? <div className="mb-4 flex flex-wrap items-center gap-2 text-[0.74rem] text-slate-500"><span>{messages.searchesUsed}</span>{relatedQueries.map((value) => <span className="chip" key={value} dir="auto">{value}</span>)}</div> : null}
          {notice && articles.length > 0 ? <p role="status" className="mb-4 rounded-2xl bg-amber-50 p-4 text-sm text-amber-900">{notice}</p> : null}
          {phase === "loading" ? (
            <div className="grid gap-3 md:grid-cols-2"><SkeletonCard /><SkeletonCard /><SkeletonCard /><SkeletonCard /></div>
          ) : phase === "idle" ? (
            <EmptyResults title={messages.emptyTitle} body={messages.emptyBody} />
          ) : phase === "error" || articles.length === 0 ? (
            <EmptyResults title={emptyTitle || messages.noResultsTitle} body={notice || messages.noResultsBody} />
          ) : (
            <>
              <div className="card p-3 sm:p-4">
                <div className="flex flex-col gap-3 lg:flex-row lg:items-center">
                  <div className="pill-input flex h-10 min-w-0 flex-1 items-center gap-2 px-3">
                    <Search size={16} className="shrink-0 text-slate-400" />
                    <input value={text} onChange={(event) => setText(event.target.value)} placeholder={messages.filterPlaceholder} className="min-w-0 flex-1 bg-transparent text-sm outline-none placeholder:text-slate-400" dir="auto" />
                    {text ? <button type="button" onClick={() => setText("")} className="text-slate-400" aria-label={messages.clearFilters}><X size={15} /></button> : null}
                  </div>
                  <div className="flex items-center justify-between gap-2">
                    <div className="segmented shrink-0" role="group" aria-label={messages.sortLabel}>
                      <button type="button" data-active={sort === "relevance"} onClick={() => setSort("relevance")}>{messages.sortRelevant}</button>
                      <button type="button" data-active={sort === "newest"} onClick={() => setSort("newest")}>{messages.sortNewest}</button>
                      <button type="button" data-active={sort === "oldest"} onClick={() => setSort("oldest")}>{messages.sortOldest}</button>
                    </div>
                    <button type="button" onClick={() => setGrouped((value) => !value)} aria-pressed={grouped} className="btn-ghost h-9 gap-1.5 px-3 text-[0.75rem]" style={{ background: grouped ? "var(--teal-soft)" : undefined, borderColor: grouped ? "rgba(15,163,163,0.35)" : undefined }}>
                      <Layers3 size={14} />
                      <span className="hidden sm:inline">{messages.groupBySource}</span>
                    </button>
                  </div>
                </div>
                <div className="mt-3 flex flex-wrap items-center gap-2 border-t border-[color:var(--line)] pt-3">
                  <button type="button" onClick={() => setSourceFilter("all")} className="chip" data-active={sourceFilter === "all"}>{messages.allSources}</button>
                  {sourceOptions.map((type) => <button type="button" key={type} onClick={() => setSourceFilter(type)} className="chip" data-active={sourceFilter === type}>{sourceLabel(type, messages)}</button>)}
                  <span className="mx-1 hidden h-5 w-px bg-[color:var(--line)] sm:block" />
                  <button type="button" onClick={() => setLanguageFilter("all")} className="chip" data-active={languageFilter === "all"}>{messages.allLanguages}</button>
                  {languageOptions.map((language) => <button type="button" key={language} onClick={() => setLanguageFilter(language)} className="chip" data-active={languageFilter === language}>{languageLabel(language, messages)}</button>)}
                  {hasFilters ? <button type="button" onClick={clearFilters} className="ms-auto inline-flex items-center gap-1 text-[0.72rem] font-bold text-[color:var(--teal-dark)]"><X size={13} />{messages.clearFilters}</button> : null}
                </div>
                <details className="mt-3 rounded-xl border border-[color:var(--line)] p-3">
                  <summary className="cursor-pointer text-[0.78rem] font-bold text-[color:var(--navy)]">{messages.publishers} · {publishers.length || messages.allPublishers}</summary>
                  <p className="mt-2 text-xs text-slate-500">{messages.publisherHint}</p>
                  <button type="button" className="chip mt-3" aria-pressed={!publishers.length} onClick={() => setPublishers([])}>{messages.allPublishers}</button>
                  <fieldset className="mt-3 grid max-h-48 gap-2 overflow-y-auto sm:grid-cols-2">
                    <legend className="sr-only">{messages.publishers}</legend>
                    {publisherOptions.map(publisher => <label key={publisher.key} className="flex cursor-pointer items-center gap-2 text-sm">
                      <input type="checkbox" checked={publishers.includes(publisher.key)} onChange={() => togglePublisher(publisher.key)} className="accent-teal-600" />
                      <span dir="auto">{publisher.label} ({publisher.count})</span>
                    </label>)}
                  </fieldset>
                </details>
                {publishers.length ? <div className="mt-3 flex flex-wrap gap-2">{publisherOptions.filter(p => publishers.includes(p.key)).map(p =>
                  <button type="button" key={p.key} className="chip gap-1" aria-label={`${messages.clearFilters}: ${p.label}`} onClick={() => togglePublisher(p.key)}><span dir="auto">{p.label}</span><X size={12} /></button>
                )}</div> : null}
                <div role="status" className="mt-3 text-[0.72rem] font-semibold text-slate-400">{formatMessage(messages.filteredCount, { shown: filtered.length, total: articles.length })}</div>
              </div>

              {filtered.length === 0 ? <div className="mt-4"><EmptyResults title={messages.noResultsTitle} body={messages.noFilteredResults} /></div> : grouped ? (
                <div className="mt-5 space-y-7">
                  {groups.map((group) => <div key={group.type}><div className="mb-3 flex items-center gap-2"><span className="text-sm font-extrabold text-[color:var(--navy)]">{sourceLabel(group.type, messages)}</span><span className="chip">{group.items.length}</span></div><div className="grid gap-3 md:grid-cols-2">{group.items.map((article, index) => <ArticleCard key={article.canonical_url || `${article.title}-${index}`} article={article} index={index} visionBusyKey={visionBusyKey} visionDisabled={visionDisabled} onAnalyzeImage={onAnalyzeImage} onOpenAnalysis={onOpenAnalysis} />)}</div></div>)}
                </div>
              ) : (
                <div className="mt-5 grid gap-3 md:grid-cols-2">{filtered.map((article, index) => <ArticleCard key={article.canonical_url || `${article.title}-${index}`} article={article} index={index} visionBusyKey={visionBusyKey} visionDisabled={visionDisabled} onAnalyzeImage={onAnalyzeImage} onOpenAnalysis={onOpenAnalysis} />)}</div>
              )}
            </>
          )}
        </div>
      </div>
    </section>
  );
}

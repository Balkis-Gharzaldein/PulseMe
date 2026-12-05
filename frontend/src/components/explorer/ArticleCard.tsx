"use client";

import { useMemo, useState } from "react";
import { ChevronDown, Clock3, ExternalLink, Sparkles } from "lucide-react";
import type { FreshArticle } from "@/lib/api/types";
import { analyzeArticle } from "@/lib/analysis/article";
import { ArticleNlp } from "@/components/insights/NlpInsights";
import { VisualCard } from "./VisualCard";
import { useI18n } from "@/lib/i18n/LocaleProvider";
import { formatDate } from "@/lib/format";
import { publisherColor, publisherInitial } from "@/lib/sources";
import { languageKey } from "@/lib/text/arabic";

function Badge({ children }: { children: string }) {
  return (
    <span className="rounded-full bg-slate-100 px-2 py-0.5 text-[0.65rem] font-semibold text-slate-500">
      {children}
    </span>
  );
}

function Fact({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-2xl border border-[color:var(--line)] bg-white p-3">
      <dt className="text-[0.63rem] font-bold uppercase tracking-[0.12em] text-slate-400">{label}</dt>
      <dd className="mt-1.5 clamp-2 text-[0.76rem] font-semibold leading-5 text-[color:var(--navy)]" dir="auto">
        {value}
      </dd>
    </div>
  );
}

export function ArticleCard({ article, index, visionBusyKey, visionDisabled = false, onAnalyzeImage, onOpenAnalysis }: { article: FreshArticle; index: number; visionBusyKey?: string | null; visionDisabled?: boolean; onAnalyzeImage?: (key: string) => void; onOpenAnalysis?: (article: FreshArticle) => void }) {
  const { locale, messages } = useI18n();
  const [open, setOpen] = useState(false);
  const analysis = useMemo(() => analyzeArticle(article), [article]);
  const formattedDate = formatDate(article.published_at, locale);
  const date = formattedDate ? `${article.date_is_estimated ? `${messages.estimatedDate} ` : ""}${formattedDate}` : messages.unknownDate;
  const dateSource = article.date_source === "rss" ? messages.dateSourceRss
    : article.date_source === "publisher" ? messages.dateSourcePublisher
    : article.date_source === "search_relative" ? messages.dateSourceEstimate
    : article.date_source === "search" ? messages.dateSourceSearch : messages.unknownDate;
  const dateEvidence = [dateSource, article.date_original_text].filter(Boolean).join(" · ");
  const language = languageKey(article.language);
  const languageLabel = language === "ar" ? messages.languageAr : language === "en" ? messages.languageEn : messages.languageOther;
  const contentLabel =
    article.extracted_text
      ? messages.contentExtracted
      : article.content_type === "full"
      ? messages.contentFull
      : article.content_type === "excerpt"
        ? messages.contentExcerpt
        : messages.contentMetadata;
  const sourceTypeLabel =
    article.source_type === "web_search"
      ? messages.sourceWebSearch
      : article.source_type === "rss"
        ? messages.sourceRss
        : messages.sourceWebsite;
  const excerpt = article.excerpt || article.content || "";
  const url = article.source_url || article.canonical_url;

  return (
    <article
      className="card reveal overflow-hidden"
      style={{ animationDelay: `${Math.min(index, 8) * 35}ms` }}
    >
      <div className="p-5">
        {article.main_image_url ? <img src={article.main_image_url} alt="" loading="lazy" referrerPolicy="no-referrer" onError={(event) => { event.currentTarget.style.display = "none"; }} className="mb-4 h-40 w-full rounded-2xl object-cover" /> : null}
        <div className="flex items-start gap-3">
          <span className="avatar-tile h-10 w-10 text-sm" style={{ background: publisherColor(article.source_name) }}>
            {publisherInitial(article.source_name)}
          </span>
          <div className="min-w-0 flex-1">
            <div className="flex min-w-0 flex-wrap items-center gap-x-2 gap-y-1">
              <bdi className="max-w-full truncate text-[0.82rem] font-bold text-[color:var(--navy)]" dir="auto">
                {article.source_name}
              </bdi>
              <time dateTime={article.published_at ?? undefined} title={dateEvidence} className="max-w-full text-[0.7rem] leading-5 text-slate-500"><bdi>{date}</bdi></time>
            </div>
            <div className="mt-1.5 flex flex-wrap gap-1.5">
              <Badge>{languageLabel}</Badge>
              <Badge>{contentLabel}</Badge>
              <Badge>{sourceTypeLabel}</Badge>
              {article.origin ? <Badge>{article.origin === "archive" ? messages.originArchive : messages.originLive}</Badge> : null}
            </div>
          </div>
        </div>

        <h3 className="clamp-3 mt-4 text-[1.02rem] font-extrabold leading-7 text-[color:var(--navy)]" dir="auto">
          {article.title}
        </h3>
        {excerpt ? (
          <p className="clamp-3 mt-2 text-[0.82rem] leading-6 text-[color:var(--muted)]" dir="auto">
            {excerpt}
          </p>
        ) : null}

        <div className="mt-4 flex flex-wrap items-center justify-between gap-2 border-t border-[color:var(--line)] pt-3.5">
          <span className="inline-flex items-center gap-1.5 text-[0.72rem] font-semibold text-slate-400">
            <Clock3 size={13} />
            {analysis.readingMinutes} {messages.minutes}
          </span>
          <div className="flex items-center gap-1.5">
            <a
              href={url}
              target="_blank"
              rel="noreferrer noopener"
              className="btn-ghost inline-flex h-8 w-8 px-0"
              aria-label={messages.openOriginal}
            >
              <ExternalLink size={14} />
            </a>
            <button
              type="button"
              onClick={() => onOpenAnalysis ? onOpenAnalysis(article) : setOpen((value) => !value)}
              aria-expanded={open}
              className="btn-ghost h-8 px-3 text-[0.74rem]"
            >
              <Sparkles size={13} style={{ color: "var(--teal)" }} />
              {open ? messages.hideAnalysis : messages.viewAnalysis}
              <ChevronDown size={13} className={`transition-transform ${open ? "rotate-180" : ""}`} />
            </button>
          </div>
        </div>
        {!onOpenAnalysis ? <VisualCard article={article} busy={Boolean(visionBusyKey && visionBusyKey === article.visual?.image_key)} disabled={visionDisabled} onAnalyze={onAnalyzeImage} /> : null}
      </div>

      {open ? (
        <div className="analysis-open border-t border-[color:var(--line)] bg-[#fbfcfe] p-5">
          <ArticleNlp article={article} />
          <div className="grid gap-5 sm:grid-cols-[1.4fr_1fr]">
            <div>
              <p className="text-[0.68rem] font-black uppercase tracking-[0.18em] text-slate-400">
                {messages.summaryLabel}
              </p>
              <p className="mt-2 text-[0.86rem] leading-6 text-slate-700" dir="auto">
                {analysis.summary || messages.noExcerpt}
              </p>
              {analysis.keyTerms.length ? (
                <>
                  <p className="mt-4 text-[0.68rem] font-black uppercase tracking-[0.18em] text-slate-400">
                    {messages.keyTerms}
                  </p>
                  <div className="mt-2 flex flex-wrap gap-1.5">
                    {analysis.keyTerms.map((term) => (
                      <span className="chip text-[0.72rem]" key={term.term} dir="auto">
                        {term.term}
                      </span>
                    ))}
                  </div>
                </>
              ) : null}
            </div>
            <dl className="grid grid-cols-2 gap-2">
              <Fact label={messages.sourceLabel} value={article.source_name} />
              <Fact label={messages.publishedLabel} value={date} />
              {article.modified_at ? <Fact label={messages.modifiedLabel} value={formatDate(article.modified_at, locale) ?? messages.unknownDate} /> : null}
              <Fact label={messages.languageLabel} value={languageLabel} />
              <Fact label={messages.contentTypeLabel} value={contentLabel} />
            </dl>
          </div>
        </div>
      ) : null}
    </article>
  );
}

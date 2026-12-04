"use client";

import { BarChart3, Languages, Newspaper, Sparkles } from "lucide-react";
import { useState } from "react";
import type { FreshArticle } from "@/lib/api/types";
import { SectionHeading } from "@/components/ui/SectionHeading";
import { useI18n } from "@/lib/i18n/LocaleProvider";
import { formatMessage } from "@/lib/i18n/dictionary";
import { formatDate, formatNumber } from "@/lib/format";
import { buildInsights } from "@/lib/insights/aggregate";
import { NlpInsights } from "./NlpInsights";
import { VisualInsights } from "./VisualInsights";

function sourceLabel(type: string, messages: ReturnType<typeof useI18n>["messages"]): string {
  return type === "web_search" ? messages.sourceWebSearch : type === "rss" ? messages.sourceRss : messages.sourceWebsite;
}

function contentLabel(type: string, messages: ReturnType<typeof useI18n>["messages"]): string {
  return type === "full" ? messages.contentFull : type === "excerpt" ? messages.contentExcerpt : messages.contentMetadata;
}

export function InsightsSection({ articles }: { articles: FreshArticle[] }) {
  const { locale, messages } = useI18n();
  const [includeEstimates, setIncludeEstimates] = useState(false);
  const data = buildInsights(articles, includeEstimates);
  const maxSource = Math.max(1, ...data.sourceMix.map((entry) => entry.count));
  const maxLanguage = Math.max(1, ...data.languageMix.map((entry) => entry.count));
  const maxContent = Math.max(1, ...data.contentMix.map((entry) => entry.count));
  const maxTerm = Math.max(1, ...data.topTerms.map((entry) => entry.count));
  const maxTimeline = Math.max(1, ...data.timeline.map((entry) => entry.count));

  return (
    <section id="insights" className="relative px-4 py-14 sm:px-6 sm:py-20">
      <div className="mx-auto max-w-6xl">
        <SectionHeading index="04" title={messages.insightsTitle} subtitle={messages.insightsSubtitle} />

        {data.total === 0 ? (
          <div className="card mt-7 flex flex-col items-center justify-center px-6 py-14 text-center">
            <span className="squircle inline-flex h-14 w-14 items-center justify-center" style={{ background: "var(--teal-soft)", color: "var(--teal)" }}><BarChart3 size={24} /></span>
            <p className="mt-4 text-sm font-semibold text-[color:var(--muted)]">{messages.insightsEmpty}</p>
          </div>
        ) : (
          <>
            <NlpInsights articles={articles} />
            <VisualInsights articles={articles} />
            <p className="mt-5 text-[0.78rem] font-semibold text-slate-400">{formatMessage(messages.insightsScope, { n: formatNumber(data.total, locale) })}</p>

            <div className="mt-5 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
              <Stat icon={<Newspaper size={17} />} value={data.total} label={messages.statArticles} />
              <Stat icon={<Sparkles size={17} />} value={data.sourceMix.length} label={messages.statSources} />
              <Stat icon={<Languages size={17} />} value={data.languageMix.length} label={messages.statLanguages} />
              <Stat icon={<span className="text-sm font-black">#</span>} value={data.topTerms[0]?.term || "—"} label={messages.statTopTerm} text />
            </div>

            <div className="mt-3 grid gap-3 lg:grid-cols-[1.35fr_0.65fr]">
              <InsightCard title={messages.bySource}>
                <div className="space-y-4">
                  {data.sourceMix.map((entry, index) => <MixBar key={entry.key} label={sourceLabel(entry.key, messages)} count={entry.count} max={maxSource} index={index} />)}
                </div>
              </InsightCard>
              <InsightCard title={messages.byLanguage}>
                <div className="space-y-4">
                  {data.languageMix.map((entry, index) => <MixBar key={entry.key} label={entry.key === "ar" ? messages.languageAr : entry.key === "en" ? messages.languageEn : messages.languageOther} count={entry.count} max={maxLanguage} index={index} />)}
                </div>
              </InsightCard>
            </div>

            <InsightCard title={messages.timeline} className="mt-3">
              <p className="mb-3 text-[0.76rem] leading-6 text-slate-500">{formatMessage(messages.dateCoverage, { reported: data.reportedDates, estimated: data.estimatedDates, unknown: data.unknownDates, total: data.total })}</p>
              {data.estimatedDates > 0 ? <label className="mb-4 flex cursor-pointer items-center gap-2 text-[0.76rem] text-slate-500"><input type="checkbox" checked={includeEstimates} onChange={(event) => setIncludeEstimates(event.target.checked)} className="accent-teal-600" />{messages.includeEstimatedDates}</label> : null}
              {data.timeline.length === 0 ? (
                <p className="py-8 text-center text-sm text-slate-400">{data.estimatedDates > 0 ? messages.noReportedDates : messages.noDates}</p>
              ) : (
                <div>
                  <div className="flex h-44 items-end gap-1.5 border-b border-[color:var(--line)] px-1 pt-5 sm:gap-2">
                    {data.timeline.map((point, index) => (
                      <div key={point.date} className="group flex h-full flex-1 items-end justify-center" title={`${point.date}: ${point.count}`}>
                        <div className="w-full max-w-8 rounded-t-xl bg-gradient-to-t from-[var(--teal)] to-[var(--mint)] opacity-80 transition-opacity group-hover:opacity-100" style={{ height: `${Math.max(9, (point.count / maxTimeline) * 100)}%`, animation: `bar-grow 600ms ${index * 35}ms both` }} />
                      </div>
                    ))}
                  </div>
                  <div className="mt-2 flex justify-between text-[0.68rem] font-semibold text-slate-400">
                    <span>{formatDate(data.timeline[0].date, locale) || data.timeline[0].date}</span>
                    <span>{formatDate(data.timeline[data.timeline.length - 1].date, locale) || data.timeline[data.timeline.length - 1].date}</span>
                  </div>
                </div>
              )}
            </InsightCard>

            <div className="mt-3 grid gap-3 lg:grid-cols-[1.35fr_0.65fr]">
              <InsightCard title={messages.topTerms}>
                <div className="space-y-3">
                  {data.topTerms.map((term, index) => <div key={term.term} className="flex items-center gap-3"><span className="w-5 text-center text-[0.7rem] font-black text-slate-300">{index + 1}</span><span className="min-w-0 flex-1 truncate text-sm font-bold text-[color:var(--navy)]" dir="auto">{term.term}</span><div className="hidden h-2 w-32 overflow-hidden rounded-full bg-slate-100 sm:block"><div className="bar-fill" style={{ width: `${(term.count / maxTerm) * 100}%` }} /></div><span className="w-12 text-end text-[0.72rem] font-semibold text-slate-400">{term.count} {messages.mentions}</span></div>)}
                </div>
              </InsightCard>
              <InsightCard title={messages.contentMix}>
                <div className="space-y-4">
                  {data.contentMix.map((entry, index) => <MixBar key={entry.key} label={contentLabel(entry.key, messages)} count={entry.count} max={maxContent} index={index} />)}
                </div>
              </InsightCard>
            </div>
          </>
        )}
      </div>
    </section>
  );
}

function Stat({ icon, value, label, text = false }: { icon: React.ReactNode; value: number | string; label: string; text?: boolean }) {
  return <div className="card flex items-center gap-3 p-4"><span className="squircle inline-flex h-10 w-10 shrink-0 items-center justify-center" style={{ background: "var(--teal-soft)", color: "var(--teal)" }}>{icon}</span><div className="min-w-0"><div className={`truncate font-extrabold text-[color:var(--navy)] ${text ? "text-base" : "text-2xl"}`} dir="auto">{value}</div><div className="mt-0.5 text-[0.68rem] font-bold uppercase tracking-[0.12em] text-slate-400">{label}</div></div></div>;
}

function MixBar({ label, count, max, index }: { label: string; count: number; max: number; index: number }) {
  return <div><div className="mb-1.5 flex items-center justify-between gap-3"><span className="text-[0.82rem] font-bold text-[color:var(--navy)]" dir="auto">{label}</span><span className="text-[0.72rem] font-bold text-slate-400">{count}</span></div><div className="bar-track"><div className="bar-fill" style={{ width: `${(count / max) * 100}%`, animationDelay: `${index * 60}ms` }} /></div></div>;
}

function InsightCard({ title, children, className = "" }: { title: string; children: React.ReactNode; className?: string }) {
  return <div className={`card p-5 sm:p-6 ${className}`}><h3 className="mb-5 text-sm font-extrabold text-[color:var(--navy)]">{title}</h3>{children}</div>;
}

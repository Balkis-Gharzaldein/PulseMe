"use client";

import { useMemo, useState } from "react";
import type { FreshArticle } from "@/lib/api/types";
import { useI18n } from "@/lib/i18n/LocaleProvider";
import { formatMessage } from "@/lib/i18n/dictionary";
import { formatNumber } from "@/lib/format";
import { analysisCoverage, ENTITY_TYPES, nerReady, sentimentReady, topEntities } from "@/lib/insights/nlp";
import { SentimentDonut, SentimentTimeline, type SentimentCounts } from "./SentimentCharts";


export function ArticleNlp({ article }: { article: FreshArticle }) {
  const { messages: m, locale } = useI18n();
  const a = article.analysis;
  const names = { positive: m.nlpPositive, neutral: m.nlpNeutral, negative: m.nlpNegative };
  const types = { PER: m.nlpPer, ORG: m.nlpOrg, LOC: m.nlpLoc, MISC: m.nlpMisc };
  const hasSentiment = sentimentReady(article);
  const hasNer = nerReady(article);
  const missing = a?.status === "skipped" ? m.nlpSkipped : a?.status === "failed" ? m.nlpFailed
    : a?.reason === "memory_pressure" ? m.nlpMemory : a?.status === "stale" ? m.nlpStale
    : a?.status === "busy" ? m.nlpDeferred : a?.status === "unavailable" ? m.nlpUnavailable : m.nlpPending;
  const scope = a?.text_scope === "title" ? m.nlpScopeTitle : a?.text_scope === "snippet" ? m.nlpScopeSnippet
    : a?.text_scope === "content_lead" ? m.nlpScopeContent : a?.text_scope === "extracted_lead" ? m.nlpScopeExtracted : a && a.status !== "pending" ? m.nlpScopeUnknown : m.nlpScope;
  const groups = hasNer ? a?.entity_groups ?? [] : [];
  return <div className="mb-5 rounded-2xl border border-[color:var(--line)] bg-white p-4 text-sm leading-6" data-testid="article-nlp">
    <p className="font-bold">{m.nlpTitle}</p>
    <p className="mt-2 font-semibold" title={m.nlpAccuracyNote}>
      {hasSentiment && a?.sentiment ? <>{names[a.sentiment.label]} · {m.nlpModelConfidence}: <bdi dir="ltr" className="tabular-nums">{formatNumber(Math.round(a.sentiment.confidence * 100), locale)}%</bdi></> : missing}
    </p>
    {ENTITY_TYPES.map(type => {
      const entities = groups.filter(entity => entity.label === type);
      return entities.length ? <div key={type} className="mt-3"><h5 className="text-xs font-bold text-slate-500">{types[type]}</h5><div className="mt-2 flex flex-wrap gap-2">
        {entities.map(entity => <span className="chip max-w-full flex-wrap text-xs" key={entity.normalized_text} title={entity.variants.join(" · ")}>
          <bdi dir="auto" className="break-words">{entity.text}</bdi><span className="text-slate-500">×<bdi>{formatNumber(entity.mention_count, locale)}</bdi></span>
        </span>)}
      </div></div> : null;
    })}
    {hasNer && !a?.processing_version && a?.entities.length ? <p className="mt-2 text-xs text-slate-500">{m.nlpProcessingPending}</p> : hasNer && !groups.length ? <p className="mt-2 text-xs text-slate-500">{m.nlpEmptyEntities}</p> : null}
    {a?.entity_processing?.rejected_spans ? <p className="mt-2 text-xs text-slate-500">{formatMessage(m.nlpFiltered, { count: formatNumber(a.entity_processing.rejected_spans, locale) })}</p> : null}
    <p className="mt-3 text-xs text-slate-500">{scope}</p>
    <p className="mt-1 text-xs text-slate-500">{m.nlpSentimentScope}</p>
    {Object.keys(a?.task_errors ?? {}).length ? <p className="mt-2 text-xs text-amber-800">{formatMessage(m.nlpTaskMissing, { tasks: Object.keys(a?.task_errors ?? {}).map(task => task === "ner" ? m.nlpNerTask : m.nlpSentimentTask).join(" · ") })}</p> : null}
  </div>;
}

export function NlpInsights({ articles }: { articles: FreshArticle[] }) {
  const { messages: m, locale } = useI18n();
  const [estimates, setEstimates] = useState(false);
  const sentiment = articles.filter(sentimentReady);
  const ner = articles.filter(nerReady);
  const coverage = analysisCoverage(articles);
  const entities = useMemo(() => topEntities(articles), [articles]);
  const types = { PER: m.nlpPer, ORG: m.nlpOrg, LOC: m.nlpLoc, MISC: m.nlpMisc };
  const average = sentiment.length ? sentiment.reduce((n, a) => n + (a.analysis?.sentiment?.confidence ?? 0), 0) / sentiment.length : null;
  const days = new Map<string, SentimentCounts>();
  const counts: SentimentCounts = { positive: 0, neutral: 0, negative: 0 };
  sentiment.forEach(a => {
    counts[a.analysis!.sentiment!.label]++;
    if (!a.published_at || (a.date_is_estimated && !estimates)) return;
    const date = new Date(a.published_at);
    if (!Number.isFinite(date.getTime())) return;
    const key = date.toISOString().slice(0, 10);
    const dailyCounts = days.get(key) ?? { positive: 0, neutral: 0, negative: 0 };
    dailyCounts[a.analysis!.sentiment!.label] += 1;
    days.set(key, dailyCounts);
  });
  return <div className="card mt-4 p-5" data-testid="nlp-insights">
    <h3 className="text-base font-extrabold text-[color:var(--navy)]">{m.nlpTitle}</h3>
    <p className="mt-2 text-xs text-slate-500">{formatMessage(m.nlpCoverage, { sentiment: sentiment.length, ner: ner.length, total: articles.length })}</p>
    <p className="mt-1 text-xs leading-6 text-slate-500">{m.nlpSelectedScope}</p>
    <p className="mt-2 rounded-xl bg-slate-50 p-3 text-xs leading-6">{formatMessage(m.nlpStatuses, Object.fromEntries(Object.entries(coverage).map(([key, count]) => [key, formatNumber(count, locale)])))}</p>
    <p className="mt-2 text-xs leading-6 text-slate-500">{m.nlpScope}</p>
    <div className="mt-4"><SentimentDonut counts={counts} /></div>
    <p className="mt-3 text-xs text-slate-600">{m.nlpConfidence}: <bdi dir="ltr" className="font-semibold tabular-nums">{average === null ? "—" : `${formatNumber(Math.round(average * 100), locale)}%`}</bdi></p>
    <p className="mt-1 text-xs leading-6 text-slate-500">{m.nlpAccuracyNote}</p>
    <p className="mt-5 text-xs leading-6 text-slate-500">{m.nlpFrequencyNote}</p>
    <div className="mt-5 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
      {ENTITY_TYPES.map(type => {
        return <div key={type} className="min-w-0 rounded-2xl bg-slate-50 p-3"><h4 className="text-sm font-bold">{types[type]}</h4>
          {entities[type].map(e => <div className="mt-3 border-t border-slate-200 pt-2 text-xs" key={e.normalized_text}>
            <bdi dir="auto" className="block break-words font-semibold leading-6">{e.text}</bdi>
            <p className="mt-1 text-slate-500">{formatMessage(m.nlpFrequency, { mentions: formatNumber(e.mentions, locale), articles: formatNumber(e.articles, locale) })}</p>
          </div>)}
          {entities[type].length === 0 ? <p className="mt-3 text-xs text-slate-500">{m.nlpEmptyEntities}</p> : null}
        </div>;
      })}
    </div>
    <h4 className="mt-6 text-sm font-semibold">{m.nlpTimeline}</h4>
    {articles.some(a => a.date_is_estimated) ? <label className="mt-2 flex items-center gap-2 text-xs"><input type="checkbox" checked={estimates} onChange={e => setEstimates(e.target.checked)} />{m.includeEstimatedDates}</label> : null}
    <SentimentTimeline days={[...days.entries()].sort(([a], [b]) => a.localeCompare(b)).slice(-14).map(([date, counts]) => ({ date, counts }))} />
  </div>;
}

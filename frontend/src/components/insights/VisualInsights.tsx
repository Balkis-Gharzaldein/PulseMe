"use client";

import { useMemo } from "react";
import type { FreshArticle } from "@/lib/api/types";
import { visualInsights, VISUAL_THEMES } from "@/lib/insights/vision";
import { SENTIMENT_LABELS } from "@/lib/insights/nlp";
import { useI18n } from "@/lib/i18n/LocaleProvider";
import { formatMessage } from "@/lib/i18n/dictionary";
import { formatNumber } from "@/lib/format";
import { SentimentDonut } from "./SentimentCharts";

export function VisualInsights({ articles }: { articles: FreshArticle[] }) {
  const { messages: m, locale } = useI18n();
  const data = useMemo(() => visualInsights(articles), [articles]);
  const names = { positive: m.nlpPositive, neutral: m.nlpNeutral, negative: m.nlpNegative };
  const themes = { celebration: m.cvCelebration, destruction: m.cvDestruction, conflict: m.cvConflict, protest: m.cvProtest, calm: m.cvCalm };
  const number = (n: number) => formatNumber(n, locale);
  return <div className="card mt-4 p-5" data-testid="visual-insights">
    <h3 className="font-extrabold text-[color:var(--navy)]">{m.cvTitle}</h3>
    <p className="mt-2 text-xs leading-6 text-slate-500">{m.cvPreliminary}</p>
    <p className="mt-2 text-sm">{m.cvUnique}: <bdi>{number(data.uniqueImages)}</bdi> · {m.cvAnalyzed}: <bdi>{number(data.analyzed)}</bdi></p>
    <div className="mt-4 grid gap-4 lg:grid-cols-2">
      <SentimentDonut counts={data.sentiment} title={m.cvDistribution} />
      <div className="rounded-2xl border border-[color:var(--line)] p-4">
        {VISUAL_THEMES.map(theme => <div key={theme} className="mb-3 flex justify-between gap-3 text-sm"><span>{themes[theme]}</span><bdi>{number(data.themes[theme])}</bdi></div>)}
        <p className="mt-4 text-xs leading-6 text-slate-500">{formatMessage(m.cvExcluded, { uncertain: number(data.uncertain), unsuitable: number(data.unsuitable) })}</p>
        <p className="mt-4 text-xs leading-6">{formatMessage(m.cvFaceSummary, { faces: number(data.faces.detected), images: number(data.faces.images) })}</p>
        <p className="mt-2 text-xs leading-6 text-slate-500">{formatMessage(m.cvFaceBuckets, { zero: number(data.faces.zero), one: number(data.faces.one), multiple: number(data.faces.multiple) })}</p>
      </div>
    </div>
    <h4 className="mt-5 text-sm font-bold">{m.cvCoverage}</h4>
    <div className="mt-3 overflow-x-auto"><table className="w-full text-start text-xs"><thead><tr>{[m.sourceLabel, m.statArticles, m.cvAvailable, m.cvValid, m.cvAnalyzed].map(label => <th key={label} className="p-2 text-start">{label}</th>)}</tr></thead>
      <tbody>{data.publishers.map(p => <tr key={p.name} className="border-t border-slate-100"><th className="p-2 text-start font-normal"><bdi dir="auto">{p.name}</bdi></th>{[p.total, p.available, p.valid, p.analyzed].map((n, i) => <td className="p-2 tabular-nums" key={i}>{number(n)}</td>)}</tr>)}</tbody>
    </table></div>
    <h4 className="mt-5 text-sm font-bold">{m.cvComparison}</h4>
    <p className="mt-2 text-xs leading-6 text-slate-500">{m.cvPairNote}</p>
    <p className="mt-2 text-xs">{formatMessage(m.cvPairs, { matching: number(data.matching), paired: number(data.paired) })}</p>
    {data.paired ? <div className="mt-3 overflow-x-auto"><table className="w-full text-start text-xs"><thead><tr><th className="p-2 text-start">{m.nlpSentimentTask} / {m.cvTitle}</th>{SENTIMENT_LABELS.map(label => <th key={label} className="p-2 text-start">{names[label]}</th>)}</tr></thead>
      <tbody>{SENTIMENT_LABELS.map(text => <tr key={text}><th className="p-2 text-start">{names[text]}</th>{SENTIMENT_LABELS.map(visual => <td className="p-2 tabular-nums" key={visual}>{number(data.comparison[text][visual])}</td>)}</tr>)}</tbody>
    </table></div> : null}
    <p className="mt-3 text-xs leading-6 text-slate-500">{m.cvScoreNote}</p>
  </div>;
}

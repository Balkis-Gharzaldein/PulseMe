"use client";

import { useId } from "react";
import { useI18n } from "@/lib/i18n/LocaleProvider";
import { formatDate, formatNumber } from "@/lib/format";
import { SENTIMENT_LABELS } from "@/lib/insights/nlp";

type Label = typeof SENTIMENT_LABELS[number];
export type SentimentCounts = Record<Label, number>;
export const SENTIMENT_COLORS = { positive: "#0d9488", neutral: "#64748b", negative: "#e11d48" };

export function SentimentDonut({ counts, title }: { counts: SentimentCounts; title?: string }) {
  const { messages: m, locale } = useI18n();
  const titleId = useId();
  const names = { positive: m.nlpPositive, neutral: m.nlpNeutral, negative: m.nlpNegative };
  const total = SENTIMENT_LABELS.reduce((n, label) => n + counts[label], 0);
  const circumference = 2 * Math.PI * 54;
  let offset = 0;
  return <figure className="rounded-2xl border border-[color:var(--line)] p-4" data-testid="sentiment-donut">
    <figcaption className="text-sm font-bold">{title || m.nlpDistribution}</figcaption>
    <div className="mt-3 flex flex-wrap items-center justify-center gap-5">
      <svg viewBox="0 0 160 160" className="h-40 w-40 shrink-0" role="img" aria-labelledby={titleId} style={{ direction: "ltr" }}>
        <title id={titleId}>{title || m.nlpDistribution}: {formatNumber(total, locale)}</title>
        <circle cx="80" cy="80" r="54" fill="none" stroke="#e8eef5" strokeWidth="18" />
        {SENTIMENT_LABELS.map(label => {
          const length = total ? counts[label] / total * circumference : 0;
          const start = offset;
          offset += length;
          return <circle key={label} cx="80" cy="80" r="54" fill="none" stroke={SENTIMENT_COLORS[label]} strokeWidth="18"
            strokeDasharray={`${length} ${circumference}`} strokeDashoffset={-start} transform="rotate(-90 80 80)" />;
        })}
        <text x="80" y="88" textAnchor="middle" fill="var(--navy)" fontSize="25" fontWeight="700">{formatNumber(total, locale)}</text>
      </svg>
      <ul className="min-w-36 space-y-3 text-sm">
        {SENTIMENT_LABELS.map(label => <li key={label} className="flex items-center justify-between gap-5">
          <span className="flex items-center gap-2"><span className="h-2.5 w-2.5 rounded-full" style={{ background: SENTIMENT_COLORS[label] }} />{names[label]}</span>
          <bdi dir="ltr" className="font-semibold tabular-nums">{formatNumber(counts[label], locale)} · {formatNumber(total ? Math.round(counts[label] / total * 100) : 0, locale)}%</bdi>
        </li>)}
      </ul>
    </div>
    {!total ? <p className="mt-2 text-xs text-slate-500">{m.nlpNoSentiment}</p> : null}
  </figure>;
}

export function SentimentTimeline({ days }: { days: { date: string; counts: SentimentCounts }[] }) {
  const { messages: m, locale } = useI18n();
  const titleId = useId();
  const names = { positive: m.nlpPositive, neutral: m.nlpNeutral, negative: m.nlpNegative };
  const max = Math.max(1, ...days.flatMap(day => Object.values(day.counts)));
  const start = days.length ? Date.parse(days[0].date) : 0;
  const span = days.length ? Date.parse(days[days.length - 1].date) - start : 0;
  const x = (date: string) => span ? 72 + (Date.parse(date) - start) / span * 546 : 345;
  const y = (value: number) => 174 - value / max * 148;
  return <figure className="mt-3 rounded-2xl border border-[color:var(--line)] p-4" data-testid="sentiment-line">
    {days.length ? <>
      <div className="relative">
      <svg viewBox="0 0 640 200" className="w-full" role="img" aria-labelledby={titleId} style={{ direction: "ltr" }}>
        <title id={titleId}>{m.nlpTimeline}</title>
        {[...new Set([0, Math.ceil(max / 2), max])].map(tick => <g key={tick}>
          <line x1="72" x2="618" y1={y(tick)} y2={y(tick)} stroke="#e8eef5" />
        </g>)}
        {SENTIMENT_LABELS.map(label => <g key={label}>
          <polyline fill="none" stroke={SENTIMENT_COLORS[label]} strokeWidth="2.5" vectorEffect="non-scaling-stroke" points={days.map(day => `${x(day.date)},${y(day.counts[label])}`).join(" ")} />
          {days.map(day => <circle key={day.date} cx={x(day.date)} cy={y(day.counts[label])} r="3.5" fill={SENTIMENT_COLORS[label]}>
            <title>{formatDate(day.date, locale)} · {names[label]}: {formatNumber(day.counts[label], locale)}</title>
          </circle>)}
        </g>)}
      </svg>
      {[...new Set([0, Math.ceil(max / 2), max])].map(tick => <span key={tick} aria-hidden="true" dir="ltr" className="absolute text-xs tabular-nums text-slate-500" style={{ left: 0, top: `${y(tick) / 2}%`, transform: "translateY(-50%)" }}>{formatNumber(tick, locale)}</span>)}
      </div>
      <figcaption className="flex justify-between gap-3 text-xs text-slate-500" dir="ltr"><bdi>{formatDate(days[0].date, locale)}</bdi><bdi>{formatDate(days[days.length - 1].date, locale)}</bdi></figcaption>
      <div className="mt-3 flex flex-wrap gap-4 text-xs">{SENTIMENT_LABELS.map(label => <span key={label} className="flex items-center gap-2"><span className="h-0.5 w-5" style={{ background: SENTIMENT_COLORS[label] }} />{names[label]}</span>)}</div>
      <details className="mt-3 text-xs text-slate-500"><summary className="cursor-pointer">{m.nlpDailyCounts}</summary>
        <div className="mt-2 overflow-x-auto"><table className="w-full text-start"><thead><tr><th className="p-2 text-start">{m.publishedLabel}</th>{SENTIMENT_LABELS.map(label => <th className="p-2 text-start" key={label}>{names[label]}</th>)}</tr></thead>
          <tbody>{days.map(day => <tr key={day.date}><th className="p-2 text-start font-normal"><bdi>{formatDate(day.date, locale)}</bdi></th>{SENTIMENT_LABELS.map(label => <td className="p-2 tabular-nums" key={label}>{formatNumber(day.counts[label], locale)}</td>)}</tr>)}</tbody>
        </table></div>
      </details>
    </> : <p className="py-5 text-sm text-slate-500">{m.noReportedDates}</p>}
  </figure>;
}

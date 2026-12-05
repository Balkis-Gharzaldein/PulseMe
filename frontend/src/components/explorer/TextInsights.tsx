"use client";

import { Building2, Globe2, Layers, Sparkles, UserRound } from "lucide-react";
import type { FreshArticle } from "@/lib/api/types";
import { analyzeArticle } from "@/lib/analysis/article";
import { formatNumber } from "@/lib/format";
import { useI18n } from "@/lib/i18n/LocaleProvider";
import { formatMessage } from "@/lib/i18n/dictionary";
import { ENTITY_TYPES, SENTIMENT_LABELS, nerReady, sentimentReady } from "@/lib/insights/nlp";
import { SENTIMENT_COLORS } from "@/components/insights/SentimentCharts";

export function TextInsights({ article, onAnalyze, busy, reading, readFailed, disabled }: {
  article: FreshArticle; onAnalyze: () => void; busy: boolean; reading: boolean; readFailed: boolean; disabled: boolean;
}) {
  const { messages: m, locale } = useI18n();
  const a = article.analysis, local = analyzeArticle(article);
  const sentiment = sentimentReady(article) ? a?.sentiment : null, hasNer = nerReady(article);
  const names = { positive: m.nlpPositive, neutral: m.nlpNeutral, negative: m.nlpNegative };
  const types = { PER: m.nlpPer, ORG: m.nlpOrg, LOC: m.nlpLoc, MISC: m.nlpMisc };
  const icons = { PER: UserRound, ORG: Building2, LOC: Globe2, MISC: Layers };
  const percent = (n: number) => `${formatNumber(Math.round(n * 1000) / 10, locale)}%`;
  const status = busy ? m.nlpAnalyzing : reading ? m.textReading : a?.reason === "memory_pressure" ? m.nlpMemory
    : a?.status === "stale" ? m.nlpStale : a?.status === "partial" ? m.textPartial
    : a?.status === "skipped" ? m.nlpSkipped : a?.status === "failed" ? m.nlpFailed
    : a?.status === "busy" ? m.nlpDeferred : a?.status === "unavailable" ? m.nlpUnavailable
    : sentiment || hasNer ? m.textComplete : m.nlpPending;
  const scope = a?.text_scope === "title" ? m.nlpScopeTitle : a?.text_scope === "snippet" ? m.nlpScopeSnippet
    : a?.text_scope === "content_lead" ? m.nlpScopeContent : a?.text_scope === "extracted_lead" ? m.nlpScopeExtracted
    : a && !["pending", "busy", "unavailable", "failed"].includes(a.status) ? m.nlpScopeUnknown : m.nlpScope;
  const refresh = a && ["success", "analyzed", "cached", "partial", "stale"].includes(a.status);
  let offset = 0;
  const circumference = Math.PI * 104;
  const { input_snapshot: snapshot, stored_result: stored, ...recorded } = a ?? {};
  return <>
    <header className="ws-insight-header"><div><h2><Sparkles size={26} />{m.textInsights}</h2><p>{m.textQuestion}</p></div></header>
    <div className="ws-text-action"><p role="status">{status}</p><button type="button" className="btn-primary" disabled={disabled || reading} onClick={onAnalyze}>{busy ? m.nlpAnalyzing : refresh ? m.textRefresh : m.textAnalyze}</button></div>
    {readFailed ? <p className="ws-text-warning" role="status">{m.textReadFailed}</p> : null}
    <section className="ws-summary"><h3>{m.summaryLabel}</h3><p dir="auto">{local.summary || m.noExcerpt}</p><small>{m.textSummaryNote}</small></section>
    <section className="ws-text-section"><h3>{m.textProbabilities}</h3>
      {sentiment ? <div className="ws-probability-chart" data-testid="text-probabilities">
        <svg viewBox="0 0 140 140" role="img" aria-label={`${names[sentiment.label]}: ${percent(sentiment.confidence)}`} style={{ direction: "ltr" }}>
          <circle cx="70" cy="70" r="52" fill="none" stroke="#e8eef5" strokeWidth="15" />
          {SENTIMENT_LABELS.map(label => { const length = (sentiment.scores[label] ?? 0) * circumference, start = offset; offset += length; return <circle key={label} cx="70" cy="70" r="52" fill="none" stroke={SENTIMENT_COLORS[label]} strokeWidth="15" strokeDasharray={`${length} ${circumference}`} strokeDashoffset={-start} transform="rotate(-90 70 70)" />; })}
          <text x="70" y="68" textAnchor="middle" fontSize="13" fill="var(--navy)">{names[sentiment.label]}</text><text x="70" y="89" textAnchor="middle" fontSize="19" fontWeight="700" fill="var(--navy)">{percent(sentiment.confidence)}</text>
        </svg>
        <div className="ws-probability-bars">{SENTIMENT_LABELS.map(label => <div key={label}><div><span>{names[label]}</span><bdi dir="ltr">{sentiment.scores[label] == null ? "—" : percent(sentiment.scores[label])}</bdi></div><div className="ws-probability-track"><span style={{ width: `${(sentiment.scores[label] ?? 0) * 100}%`, background: SENTIMENT_COLORS[label] }} /></div></div>)}</div>
      </div> : <p className="ws-muted">{m.nlpNoSentiment}</p>}
      <p className="ws-text-note">{m.nlpAccuracyNote}</p>
    </section>
    <section className="ws-text-section"><h3>{m.textEntities}</h3><div className="ws-entity-categories">{ENTITY_TYPES.map(type => {
      const groups = hasNer ? (a?.entity_groups ?? []).filter(e => e.label === type) : [], Icon = icons[type];
      return <section key={type} className={`ws-entity-category ws-entity-${type.toLowerCase()}`} data-testid={`text-entities-${type}`}><h4><Icon size={18} />{types[type]}<span>{formatNumber(groups.length, locale)}</span></h4>
        {groups.length ? groups.map(group => <details className="ws-entity-group" key={`${type}-${group.normalized_text}`}><summary><bdi dir="auto">{group.text}</bdi><span>×{formatNumber(group.mention_count, locale)} · <bdi dir="ltr">{percent(group.confidence)}</bdi></span></summary>
          <p>{m.textGroupConfidence}: <bdi dir="ltr">{percent(group.confidence)}</bdi></p><p>{m.textVariants}: {group.variants.map((v, i) => <bdi dir="auto" key={v}>{i ? " · " : ""}{v}</bdi>)}</p>
          <h5>{m.textMentions}</h5>{group.mentions?.length ? <ul>{group.mentions.map((mention, i) => <li key={i}><bdi dir="auto">{mention.text}</bdi> · <bdi dir="ltr">{percent(mention.confidence)}</bdi> · {m.textOffsets}: <bdi dir="ltr">{mention.start_char}–{mention.end_char}</bdi></li>)}</ul> : <p>{m.wsNotRecorded}</p>}
        </details>) : <p className="ws-muted">{hasNer ? m.nlpEmptyEntities : a?.task_errors?.ner ? m.textPartial : status}</p>}
      </section>;
    })}</div>
      {a?.entity_processing?.rejected_spans ? <p className="ws-text-note">{formatMessage(m.nlpFiltered, { count: formatNumber(a.entity_processing.rejected_spans, locale) })}</p> : null}
    </section>
    <p className="ws-text-note">{scope}</p><p className="ws-text-note">{m.nlpSentimentScope}</p>
    {Object.keys(a?.task_errors ?? {}).length ? <p className="ws-text-warning">{formatMessage(m.nlpTaskMissing, { tasks: Object.keys(a?.task_errors ?? {}).map(task => task === "ner" ? m.nlpNerTask : m.nlpSentimentTask).join(" · ") })}</p> : null}
    <details className="ws-text-technical" data-testid="text-technical"><summary>{m.textTechnical}</summary><p className="ws-text-note">{m.textTechnicalNote}</p>
      <h4>{m.textRecorded}</h4><pre dir="ltr">{JSON.stringify(recorded, null, 2)}</pre>
      <h4>{m.textSnapshot}</h4><div className="ws-text-snapshot" dir="auto">{snapshot ?? m.textNoSnapshot}</div>
      {stored ? <><h4>{m.textStored}</h4><pre dir="ltr">{JSON.stringify(stored, null, 2)}</pre></> : null}
    </details>
  </>;
}

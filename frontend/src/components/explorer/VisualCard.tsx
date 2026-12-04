"use client";

import type { FreshArticle } from "@/lib/api/types";
import { useI18n } from "@/lib/i18n/LocaleProvider";
import { formatNumber } from "@/lib/format";

export function VisualCard({ article, busy, disabled, onAnalyze }: {
  article: FreshArticle; busy: boolean; disabled: boolean; onAnalyze?: (key: string) => void;
}) {
  const { messages: m, locale } = useI18n();
  const visual = article.visual;
  const ready = ["cached", "analyzed"].includes(visual?.status ?? "");
  const names = { positive: m.nlpPositive, neutral: m.nlpNeutral, negative: m.nlpNegative };
  const themes: Record<string, string> = { celebration: m.cvCelebration, destruction: m.cvDestruction, conflict: m.cvConflict, protest: m.cvProtest, calm: m.cvCalm };
  const types: Record<string, string> = { photo: m.cvPhoto, graphic: m.cvGraphic, product: m.cvProduct, logo: m.cvLogo, placeholder: m.cvPlaceholder };
  const reason = visual?.reason ?? "";
  const message = !article.main_image_url ? m.cvMissing : !visual?.image_key ? m.cvRefresh
    : reason === "memory_pressure" ? m.resourceMemory
    : reason.includes("models_missing") || reason.includes("dependencies_missing") || reason === "vision_disabled" ? m.cvSetup
    : reason === "inference_busy" || reason === "model_release_pending" ? m.cvBusy
    : reason === "vision_timeout" ? m.cvTimeout
    : /image_http_(401|403|451)/.test(reason) ? m.cvRestricted
    : /image_http_(404|410)/.test(reason) ? m.cvBroken
    : visual?.status === "invalid" ? m.cvInvalid
    : visual?.status === "failed" || visual?.status === "unavailable" ? m.cvUnavailable
    : visual?.status === "cached" ? m.cvCached : ready ? m.cvReady
    : visual?.status === "validated" ? m.cvValidated : m.cvPending;
  const source = visual?.image_source || article.image_source || "";
  return <div className="mt-4 rounded-2xl border border-[color:var(--line)] bg-slate-50 p-3 text-xs leading-6" data-testid="visual-card">
    <div className="flex flex-wrap items-center justify-between gap-2"><h4 className="font-bold text-[color:var(--navy)]">{m.cvTitle}</h4>
      {article.main_image_url && visual?.image_key && onAnalyze ? <button type="button" className="btn-ghost min-h-8 px-3 text-xs" disabled={disabled} onClick={() => onAnalyze(visual.image_key!)}>{busy ? m.cvAnalyzing : m.cvAnalyze}</button> : null}
    </div>
    <p role="status" className="mt-2 text-slate-600">{busy ? m.cvAnalyzing : message}</p>
    {visual?.validation?.flags?.map(flag => <p key={flag} className="mt-1 text-amber-800">{flag === "low_resolution" ? m.cvLowResolution : flag === "low_detail" ? m.cvLowDetail : flag === "first_frame_only" ? m.cvFirstFrame : null}</p>)}
    {ready && visual ? <>
      <p className="mt-2 font-bold">{visual.suitable !== true ? m.cvUnsuitable : visual.sentiment ? names[visual.sentiment] : m.cvUncertain}</p>
      {visual.image_type ? <p>{m.cvImageType}: {types[visual.image_type] || visual.image_type}</p> : null}
      {visual.image_type === "graphic" || visual.image_type === "product" ? <p className="mt-1 text-amber-800">{m.cvGraphicNote}</p> : null}
      <div className="mt-2 flex flex-wrap gap-1.5">{visual.themes.length ? visual.themes.map(theme => <span key={theme} className="chip text-xs">{themes[theme] || theme}</span>) : <span className="text-slate-500">{m.cvNoTheme}</span>}</div>
      <p className="mt-2">{visual.face_status === "success" && visual.face_count != null ? <>{m.cvFaces}: <bdi className="font-bold tabular-nums">{formatNumber(visual.face_count, locale)}</bdi></> : m.cvFaceUnknown}</p>
      <details className="mt-2"><summary className="cursor-pointer">CLIP · {m.cvTitle}</summary><p className="mt-2 text-slate-500">{m.cvScoreNote}</p>
        <p className="mt-2 text-slate-500">{m.cvCropNote}</p>
        {(["positive", "neutral", "negative"] as const).map(label => <p key={label} className="flex justify-between gap-3"><span>{names[label]}</span><bdi dir="ltr" className="tabular-nums">{visual.similarities[label]?.toFixed(3) ?? "—"}</bdi></p>)}
      </details>
      <p className="mt-2 text-slate-500">{m.cvPreliminary}</p>
    </> : null}
    {article.main_image_url ? <p className="mt-2 text-slate-500">{source.startsWith("rss_") ? m.cvImageFeed : source === "search_thumbnail" ? m.cvImageSearch : source === "publisher_metadata" ? m.cvImagePublisher : m.cvImageUnknown}
      {visual?.validation?.width ? <> · <bdi dir="ltr">{visual.validation.width} × {visual.validation.height} {visual.validation.format}</bdi></> : null}
    </p> : null}
  </div>;
}
